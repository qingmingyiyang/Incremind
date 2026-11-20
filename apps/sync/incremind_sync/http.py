import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .errors import SyncError
from .manifest import read_manifest


def server_origin(value):
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise SyncError('sync_server_invalid') from None
    if (parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.path not in {'', '/'} or parts.query or parts.fragment):
        raise SyncError('sync_server_invalid')
    host = '[' + parts.hostname + ']' if ':' in parts.hostname else parts.hostname
    return parts.scheme + '://' + host + (':' + str(port) if port is not None else '')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        raise SyncError('sync_redirect_refused')


class Client:
    def __init__(self, server, key=None):
        self.server, self.key = server_origin(server), key
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, path, body=None, *, method=None):
        headers = {'Accept': 'application/json'}
        if self.key is not None:
            headers['Authorization'] = 'Bearer ' + self.key
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
            headers.update({'Content-Type': 'application/json', 'Origin': self.server})
        request = Request(self.server + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                if path == '/api/v2/skill-sync/manifest' and request.get_method() == 'GET':
                    return read_manifest(response)
                raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise SyncError('sync_response_invalid')
                return json.loads(raw.decode('utf-8'))
        except HTTPError as error:
            raise SyncError('sync_http_' + str(error.code)) from None
        except (URLError, TimeoutError, OSError):
            raise SyncError('sync_connection_failed') from None
        except (json.JSONDecodeError, UnicodeError):
            raise SyncError('sync_response_invalid') from None
