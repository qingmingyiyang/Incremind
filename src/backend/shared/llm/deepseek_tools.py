import base64
import json
import math
import re
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

import httpx

from .litellm_gateway import _is_consumer_cancellation
from .model_transport import ModelTransportTimeout, _OwnedHTTPAttempt


# 官方应用接口固定在这个地址，不随用户填写的 /v1、/beta 路径变化。
OCR_URL = 'https://api.deepseek.com/v1/tools/ocr'
OCR_MAX_BYTES = 100 * 1024 * 1024
OCR_TOTAL_SECONDS = 180

_MIME_TYPES = {'image/png', 'image/jpeg', 'image/webp', 'image/gif', 'application/pdf'}
_BOX = re.compile('<｜box｜>.*?<｜/box｜>', re.DOTALL)
_REF_TAG = re.compile('<｜/?ref｜>')


def is_official_deepseek_base_url(base_url):
    """与 model_prices.official_prices 使用同一组地址条件，供各 DeepSeek 工具共用。"""
    try:
        url = urlsplit(base_url)
        return (url.scheme == 'https' and url.hostname == 'api.deepseek.com'
                and url.port in (None, 443) and url.path.rstrip('/') in {'', '/v1', '/beta'}
                and not (url.username or url.password or url.query or url.fragment))
    except (ValueError, AttributeError):
        return False


def generation_deepseek_secret_ref(payload):
    """个人生成配置指向官方 DeepSeek 且保存了密钥时返回 secret_ref，否则返回 None。

    共享配置的判断和密钥取值留给调用方。
    """
    if not isinstance(payload, dict) or payload.get('provider') != 'openai':
        return None
    reference = payload.get('secret_ref')
    if (not is_official_deepseek_base_url(payload.get('base_url'))
            or not isinstance(reference, str) or not reference):
        return None
    return reference


class DeepSeekOcrError(Exception):
    """只携带固定错误码，不携带服务返回的文案、密钥或请求内容。"""

    def __init__(self, code, retryable):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class OcrResult:
    text: str
    page_count: int
    # 输出达到上限、文字不完整的页，页码从 1 开始。
    length_pages: tuple


# 官方 error.message 原文片段，匹配时忽略大小写，先于状态码判断。
_FIXED_ERRORS = (
    ('password-protected', 'deepseek_ocr_password_required'),
    ('could not be parsed or its format is not supported', 'deepseek_ocr_format_unsupported'),
    ('the file format is not supported', 'deepseek_ocr_format_unsupported'),
    ('could not be decoded', 'deepseek_ocr_image_undecodable'),
    ('more than 1000 pages', 'deepseek_ocr_too_many_pages'),
    ('file is too large', 'deepseek_ocr_file_too_large'),
    ('did not finish in time', 'deepseek_ocr_timeout'),
    ('did not finish within 180 seconds', 'deepseek_ocr_timeout'),
)
_TRANSIENT_ERRORS = (
    ('temporarily unavailable', 'deepseek_ocr_busy'),
    ('internal server error', 'deepseek_ocr_server_error'),
)
_STATUS_ERRORS = {
    400: ('deepseek_ocr_bad_request', False), 401: ('deepseek_ocr_unauthorized', False),
    402: ('deepseek_ocr_insufficient_balance', False), 403: ('deepseek_ocr_forbidden', False),
    404: ('deepseek_ocr_not_found', False), 408: ('deepseek_ocr_upload_timeout', True),
    413: ('deepseek_ocr_file_too_large', False), 429: ('deepseek_ocr_rate_limited', True),
    503: ('deepseek_ocr_busy', True),
}


def classify_ocr_error(status, message):
    """返回 (错误码, 是否可重试)；message 无法识别时只按状态码判断。"""
    text = message.lower() if isinstance(message, str) else ''
    for fragment, code in _FIXED_ERRORS:
        if fragment in text:
            return code, False
    for fragment, code in _TRANSIENT_ERRORS:
        if fragment in text:
            return code, True
    if status in _STATUS_ERRORS:
        return _STATUS_ERRORS[status]
    if isinstance(status, int) and status >= 500:
        return 'deepseek_ocr_server_error', True
    return 'deepseek_ocr_request_failed', False


def clean_ocr_text(text):
    """去掉 ref 外壳与 box 坐标，保留文字。"""
    return _REF_TAG.sub('', _BOX.sub('', text)).strip()


def parse_ocr_response(body):
    """把整个响应体（前导换行属于空白）解析为识别结果；错误对象按失败处理。"""
    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        raise DeepSeekOcrError('deepseek_ocr_response_invalid', False) from None
    if not isinstance(payload, dict):
        raise DeepSeekOcrError('deepseek_ocr_response_invalid', False)
    if 'error' in payload:
        error = payload['error']
        code, retryable = classify_ocr_error(200, error.get('message') if isinstance(error, dict) else None)
        raise DeepSeekOcrError(code, retryable)
    pages = payload.get('pages')
    if (not isinstance(pages, list) or type(payload.get('page_count')) is not int
            or payload['page_count'] != len(pages)):
        raise DeepSeekOcrError('deepseek_ocr_response_invalid', False)
    for page in pages:
        if (not isinstance(page, dict) or type(page.get('index')) is not int
                or not isinstance(page.get('text'), str)
                or page.get('finish_reason') not in {'stop', 'length'}):
            raise DeepSeekOcrError('deepseek_ocr_response_invalid', False)
    ordered = sorted(pages, key=lambda page: page['index'])
    texts = [clean_ocr_text(page['text']) for page in ordered]
    return OcrResult('\n\n'.join(text for text in texts if text), len(pages),
        tuple(page['index'] + 1 for page in ordered if page['finish_reason'] == 'length'))


def _error_from_response(response):
    try:
        error = json.loads(response.text).get('error')
        message = error.get('message') if isinstance(error, dict) else None
    except (ValueError, AttributeError):
        message = None
    code, retryable = classify_ocr_error(response.status_code, message)
    return DeepSeekOcrError(code, retryable)


class DeepSeekOcrGateway:
    def __init__(self, *, base_url, api_key_provider, egress_guard, **options):
        if not is_official_deepseek_base_url(base_url):
            raise ValueError('deepseek_ocr_endpoint_invalid')
        self.url = OCR_URL
        self.key = api_key_provider
        self.guard = egress_guard

    def complete_structured_with_usage(self, messages, *, response_model, timeout,
                                      wire_attempt_sink, retry_control=None, **options):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('deepseek_ocr_timeout_invalid')
        deadline = monotonic() + timeout
        if retry_control is not None:
            retry_control.start(timeout)

        def remaining():
            left = deadline - monotonic()
            if left <= 0:
                raise TimeoutError('deepseek_ocr_deadline_exceeded')
            if retry_control is not None:
                retry_control.checkpoint()
                left = min(left, retry_control.remaining())
            return left

        images = []
        for message in messages:
            for part in message.get('content', []):
                if not isinstance(part, dict) or part.get('type') != 'image_url':
                    continue
                header, encoded = part['image_url']['url'].split(',', 1)
                mime = header.removeprefix('data:').removesuffix(';base64')
                if header != f'data:{mime};base64' or mime not in _MIME_TYPES:
                    raise ValueError('deepseek_ocr_input_invalid')
                data = base64.b64decode(encoded, validate=True)
                if len(data) > OCR_MAX_BYTES:
                    raise DeepSeekOcrError('deepseek_ocr_file_too_large', False)
                images.append((data, mime))
        if not images:
            raise ValueError('deepseek_ocr_input_required')
        outputs, page_count, incomplete = [], 0, []
        for ordinal, (data, mime) in enumerate(images, 1):
            remaining()
            lease = self.guard('media_image_read', ('instructions', 'image'), len(data))
            handle = wire_attempt_sink.begin_model_wire_attempt()

            def wire():
                try:
                    self.guard('media_image_read', ('instructions', 'image'), len(data)).finish('succeeded')
                    # 每个 POST 独占连接和期限；禁止重定向及自动重发原件。
                    limits = (retry_control.limits if retry_control is not None else
                              {'header_timeout': timeout, 'idle_timeout': timeout})
                    transport_timeout = ModelTransportTimeout(remaining=remaining, limits=limits)
                    client = httpx.Client(follow_redirects=False, timeout=float(transport_timeout), trust_env=True)
                    attempt = _OwnedHTTPAttempt(client, transport_timeout)
                    try:
                        response = client.post(self.url, headers={'Authorization': 'Bearer ' + self.key()},
                            data={'purpose': 'text_recognition'},
                            files={'file': ('document.pdf' if mime == 'application/pdf' else
                                'image.' + mime.split('/')[1], data, mime)})
                        attempt.check()
                        # 识别结果在 200 响应体里，失败时也可能是 200 加错误对象。
                        result = (parse_ocr_response(response.text) if response.status_code == 200
                                  else self._raise(_error_from_response(response)))
                    finally:
                        attempt.close()
                    # token 用量仅供参考，不用于计费，回执只记页数。
                    handle.succeeded(usage={}, cache_observation=None)
                    return result
                except BaseException as error:
                    if (_is_consumer_cancellation(error)
                            or getattr(getattr(handle, 'control', None), 'cancel_requested', False)):
                        handle.consumer_cancelled()
                    else:
                        handle.failed_transport(error_code=error.code if isinstance(error, DeepSeekOcrError)
                            else 'deepseek_ocr_request_failed')
                    raise

            try:
                result = handle.invoke_wire(wire)
                self.guard('media_image_read', ('instructions', 'image'), 0).finish('succeeded')
            except BaseException as error:
                lease.finish('failed', error_code=error.code if isinstance(error, DeepSeekOcrError)
                    else 'deepseek_ocr_request_failed')
                raise
            lease.finish('succeeded')
            outputs.append({'text': result.text, 'description': ''})
            page_count += result.page_count
            incomplete += [{'ordinal': ordinal, 'page': page} for page in result.length_pages]
        usage = {'page_count': page_count}
        if incomplete:
            usage['length_pages'] = incomplete
        return response_model.model_validate({'images': outputs}), usage, None

    @staticmethod
    def _raise(error):
        raise error


FETCH_URL = 'https://api.deepseek.com/v1/tools/fetch'
FETCH_TIMEOUT_SECONDS = 60
FETCH_MAX_URL_CHARS = 8192


class DeepSeekFetchError(Exception):
    """只携带固定错误码，不携带服务返回的文案、密钥或请求内容。"""

    def __init__(self, code, retryable):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class FetchResult:
    title: str
    content: str


# 官方状态码表：403、404 回到本机抓取原有的错误码，其余按可重试性分类。
_FETCH_STATUS_ERRORS = {
    400: ('deepseek_fetch_bad_request', False), 401: ('deepseek_fetch_unauthorized', False),
    402: ('deepseek_fetch_insufficient_balance', False), 403: ('link_fetch_failed', False),
    404: ('link_fetch_failed', False), 408: ('deepseek_fetch_timeout', True),
    413: ('deepseek_fetch_request_too_large', False), 429: ('deepseek_fetch_rate_limited', True),
}


def classify_fetch_error(status):
    """返回 (错误码, 是否可重试)。"""
    if status in _FETCH_STATUS_ERRORS:
        return _FETCH_STATUS_ERRORS[status]
    if isinstance(status, int) and status >= 500:
        return 'deepseek_fetch_server_error', True
    return 'deepseek_fetch_request_failed', False


def parse_fetch_response(body):
    """把 200 响应体解析为标题与 Markdown 正文；没有正文按抓取失败处理。"""
    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        raise DeepSeekFetchError('deepseek_fetch_response_invalid', False) from None
    if not isinstance(payload, dict) or not isinstance(payload.get('content'), str):
        raise DeepSeekFetchError('deepseek_fetch_response_invalid', False)
    title = payload.get('title', '')
    if not isinstance(title, str):
        raise DeepSeekFetchError('deepseek_fetch_response_invalid', False)
    if not payload['content'].strip():
        raise DeepSeekFetchError('link_fetch_failed', False)
    return FetchResult(title.strip(), payload['content'])


def fetch_markdown(url, api_key):
    """代抓一个链接；单次请求，不跟随重定向，不自动重发。"""
    if not isinstance(url, str) or not url or len(url) > FETCH_MAX_URL_CHARS:
        raise DeepSeekFetchError('link_fetch_failed', False)
    try:
        with httpx.Client(follow_redirects=False, timeout=FETCH_TIMEOUT_SECONDS, trust_env=True) as client:
            response = client.post(FETCH_URL, headers={'Authorization': 'Bearer ' + api_key},
                json={'url': url})
    except httpx.HTTPError:
        # 传输异常的文字可能带请求细节，只保留固定错误码。
        raise DeepSeekFetchError('deepseek_fetch_request_failed', True) from None
    if response.status_code != 200:
        code, retryable = classify_fetch_error(response.status_code)
        raise DeepSeekFetchError(code, retryable)
    return parse_fetch_response(response.text)


def messages_contain_pdf(messages):
    return any(isinstance(part, dict) and part.get('type') == 'image_url'
               and part['image_url']['url'].startswith('data:application/pdf;base64,')
               for message in messages for part in message.get('content', []))
