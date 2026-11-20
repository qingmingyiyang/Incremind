import asyncio
import json
import os
from io import BytesIO
from threading import RLock

import pytest

from backend.memory_app.v2.image_read import _require_pdf_endpoint
from backend.recognition import RecognitionConflict
from backend.shared.llm.deepseek_tools import (
    DeepSeekOcrError, DeepSeekOcrGateway, classify_ocr_error, clean_ocr_text,
    is_official_deepseek_base_url, messages_contain_pdf, parse_ocr_response)

REF = '<｜ref｜>'
REF_END = '<｜/ref｜>'
BOX = '<｜box｜>'
BOX_END = '<｜/box｜>'


def _page(index, text, finish='stop'):
    return {'index': index, 'text': text, 'finish_reason': finish}


def _response(pages, **extra):
    return json.dumps({'id': 'ocr-9b2f4c1e-0000', 'object': 'ocr.result', 'created': 1762790000,
        'purpose': 'text_recognition', 'page_count': len(pages), 'pages': pages,
        'usage': {'input_tokens': 1536, 'output_tokens': 412, 'total_tokens': 1948}, **extra})


TITLE = f'{REF}标题{REF_END}{BOX}[[52, 40, 948, 96]]{BOX_END}'
BODY = f'{REF}第一段正文{REF_END}{BOX}[[52, 120, 948, 300]]{BOX_END}'


def test_pages_join_in_index_order_with_blank_line_and_markers_removed():
    body = '\n\n\n' + _response([_page(1, BODY), _page(0, TITLE + '\n')])
    result = parse_ocr_response(body)
    assert result.text == '标题\n\n第一段正文'
    assert result.page_count == 2
    assert result.length_pages == ()


def test_markers_removed_inside_a_page():
    assert clean_ocr_text(TITLE + '\n' + BODY) == '标题\n第一段正文'
    assert clean_ocr_text('无标记文字') == '无标记文字'


def test_length_pages_are_reported_one_based():
    result = parse_ocr_response(_response([_page(0, TITLE), _page(1, BODY, 'length')]))
    assert result.length_pages == (2,)


def test_error_object_with_status_200_fails_without_retry():
    body = '\n\n' + json.dumps({'error': {'message': 'OCR did not finish in time',
        'type': 'gateway_timeout_error', 'param': None, 'code': 'gateway_timeout_error'}})
    with pytest.raises(DeepSeekOcrError) as caught:
        parse_ocr_response(body)
    assert (caught.value.code, caught.value.retryable) == ('deepseek_ocr_timeout', False)


def test_transient_error_object_is_retryable():
    body = json.dumps({'error': {'message': 'The OCR service is temporarily unavailable. Please try again later.'}})
    with pytest.raises(DeepSeekOcrError) as caught:
        parse_ocr_response(body)
    assert caught.value.retryable is True


@pytest.mark.parametrize('body', ['', 'not json', '[]', json.dumps({'pages': []}),
    _response([_page(0, 'x')]).replace('"page_count": 1', '"page_count": 2'),
    _response([{'index': 0, 'text': 'x', 'finish_reason': 'other'}])])
def test_malformed_responses_are_rejected(body):
    with pytest.raises(DeepSeekOcrError) as caught:
        parse_ocr_response(body)
    assert (caught.value.code, caught.value.retryable) == ('deepseek_ocr_response_invalid', False)


@pytest.mark.parametrize('status,message,retryable', [
    (408, None, True), (429, None, True), (500, None, True), (502, None, True), (503, None, True),
    (504, None, True), (200, 'The OCR service is temporarily unavailable. Please try again later.', True),
    (200, 'Internal Server Error', True),
    (400, None, False), (401, None, False), (402, None, False), (403, None, False), (404, None, False),
    (413, None, False),
    (400, 'The file is password-protected and cannot be processed. Remove the password and upload it again.', False),
    (400, 'Failed to recognize the file: the file could not be parsed or its format is not supported', False),
    (400, 'Failed to recognize the file: the file format is not supported', False),
    (400, 'Failed to recognize the file: the image could not be decoded', False),
    (400, 'Failed to recognize the file: the document has more than 1000 pages', False),
    (413, 'file is too large: max 100 MiB', False),
    (200, 'OCR did not finish in time', False),
    (504, 'OCR did not finish within 180 seconds', False),
])
def test_error_classification(status, message, retryable):
    code, actual = classify_ocr_error(status, message)
    assert actual is retryable
    assert code.startswith('deepseek_ocr_')


@pytest.mark.parametrize('base_url,expected', [
    ('https://api.deepseek.com', True), ('https://api.deepseek.com/', True),
    ('https://api.deepseek.com/v1', True), ('https://api.deepseek.com/beta', True),
    ('https://api.deepseek.com:443/v1', True),
    ('http://api.deepseek.com', False), ('https://api.deepseek.com/anthropic', False),
    ('https://api.deepseek.com.evil.example', False), ('https://user:pw@api.deepseek.com', False),
    ('https://api.deepseek.com?x=1', False), ('https://api.deepseek.com:8443', False),
    ('https://free-oxr.somark.cn/api/v1', False), ('', False), (None, False)])
def test_official_base_url_matches_price_rule(base_url, expected):
    assert is_official_deepseek_base_url(base_url) is expected


def test_gateway_rejects_other_endpoints():
    with pytest.raises(ValueError, match='deepseek_ocr_endpoint_invalid'):
        DeepSeekOcrGateway(base_url='https://example.com/v1', api_key_provider=lambda: 'k', egress_guard=None)


def test_pdf_part_detection():
    pdf = {'type': 'image_url', 'image_url': {'url': 'data:application/pdf;base64,AAAA'}}
    png = {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}}
    assert messages_contain_pdf([{'role': 'user', 'content': [{'type': 'text', 'text': 'x'}, pdf]}])
    assert not messages_contain_pdf([{'role': 'user', 'content': [png]}])
    assert not messages_contain_pdf([{'role': 'user', 'content': 'text only'}])


def _images(name):
    return [{'item_id': 'item-1', 'ordinal': 1, 'identity': {'path': name}}]


@pytest.mark.parametrize('config', [
    {'base_url': 'https://free-oxr.somark.cn/api/v1', 'model': 'OXR-1.0'},
    {'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash'},
    {'base_url': 'https://api.deepseek.com/v1', 'model': 'deepseek-flash'}])
def test_pdf_endpoint_accepts_oxr_and_official_deepseek(config):
    _require_pdf_endpoint(_images('scan.pdf'), config)


def test_pdf_endpoint_rejects_other_remote_connections():
    with pytest.raises(RecognitionConflict, match='pdf_remote_requires_oxr'):
        _require_pdf_endpoint(_images('scan.pdf'),
            {'base_url': 'https://api.openai.com/v1', 'model': 'gpt-4o'})


def test_images_pass_with_any_connection():
    _require_pdf_endpoint(_images('photo.png'), {'base_url': 'https://api.openai.com/v1', 'model': 'gpt-4o'})


@pytest.fixture
def intake(tmp_path):
    from backend.memory_app.model_config import ModelConfiguration
    from backend.memory_app.processing_lease import ProcessingLease
    from backend.memory_app.workspace_intake import WorkspaceIntake
    from backend.memory_app.workspace_items import WorkspaceItems
    from core.storage_provider import SQLiteStructuredRecordStore

    records = SQLiteStructuredRecordStore(tmp_path / 'recognition.sqlite3')
    items = WorkspaceItems(records, ProcessingLease(records, 'workspace_items', 'test-ocr'), RLock())
    owner = WorkspaceIntake(tmp_path, items, ModelConfiguration(records, tmp_path))
    owner.root.mkdir()
    return owner


@pytest.mark.parametrize(('private', 'expected'), [
    (None, 'vision_remote_disabled'), ('project', 'source_text_empty'), ('original', 'source_text_empty')])
def test_real_scanned_pdf_keeps_the_applicable_failure_in_the_saved_original(intake, private, expected):
    from fastapi import UploadFile
    from PIL import Image, ImageDraw
    from backend.memory_app.source_egress import SourceEgressService
    from backend.memory_app.v2.privacy import set_private_project
    from backend.recognition import WorkScope

    if private == 'project':
        set_private_project(intake.items.records, 'default', True, 0)
    image = Image.new('RGB', (320, 120), 'white')
    ImageDraw.Draw(image).text((15, 30), 'Scanned document', fill='black')
    data = BytesIO()
    image.save(data, format='PDF')
    data.seek(0)

    async def read():
        item = await intake.add_file('default', UploadFile(data, filename='scan.pdf'))
        if private == 'original':
            row = intake.items.item_for(item['id'], 'default')
            SourceEgressService(intake.items.records).set_policy(
                WorkScope('local-user', 'default'), 'original_item', item['id'], row.revision, 0, [])
        return await intake.process(item['id'], {'project_id': 'default'})

    item = asyncio.run(read())
    assert item['status'] == 'failed' and item['error'] == expected
    assert intake.items.list_items('default')['items'][0]['error'] == expected


@pytest.mark.parametrize(('valid', 'private'), [(True, False), (True, True), (False, False)])
def test_local_ocr_original_uses_only_the_available_failure_evidence(intake, valid, private):
    from fastapi import UploadFile
    from PIL import Image
    from backend.memory_app.rebuild_storage import build_rebuild_object_store
    from backend.memory_app.v2.privacy import set_private_project
    from core.product_core.local_ocr_provider_settings import BUILTIN_WINDOWS_OCR_COMMAND, SaveLocalOcrProviderSettings

    if os.name == 'nt':
        store, _ = build_rebuild_object_store(intake.runtime_root)
        SaveLocalOcrProviderSettings(store).execute(enabled=True, command=[BUILTIN_WINDOWS_OCR_COMMAND],
            provider_name='builtin-windows-ocr', confirm_enable=True)
    if private:
        set_private_project(intake.items.records, 'default', True, 0)

    data = BytesIO()
    if valid:
        Image.new('RGB', (320, 120), 'white').save(data, format='PNG')
    else:
        data.write(b'broken image bytes')
    data.seek(0)

    async def read():
        item = await intake.add_file('default', UploadFile(data, filename='photo.png'))
        return await intake.process(item['id'], {'project_id': 'default'})

    item = asyncio.run(read())
    expected = 'vision_remote_disabled' if os.name == 'nt' and valid and not private else 'processing_failed'
    assert item['status'] == 'failed' and item['error'] == expected
