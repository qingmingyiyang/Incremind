import argparse
import json
import os
import sys
from time import monotonic
from urllib.parse import urlsplit

from playwright.sync_api import Error, TimeoutError, sync_playwright


SITE = 'https://www.xiaohongshu.com'
SITE_ORIGINS = {SITE, 'https://xiaohongshu.com'}
COOKIE_DOMAINS = {'www.xiaohongshu.com', '.www.xiaohongshu.com', 'xiaohongshu.com', '.xiaohongshu.com'}
SETTINGS = '/#view=settings&section=connect&project_id=inbox'
SAVE_PATH = '/api/v2/settings/platform-sessions/xiaohongshu'
WAIT_SECONDS = 300


class LoginError(RuntimeError):
    pass


def server_origin(value):
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError as error:
        raise argparse.ArgumentTypeError('Incremind 地址格式无效') from error
    if (not host or port == 0 or '\\' in value or any(char.isspace() or ord(char) < 32 for char in value)
            or url.username is not None or url.password is not None
            or url.path not in {'', '/'} or url.query or url.fragment
            or (url.scheme != 'https' and not (url.scheme == 'http' and host in {'127.0.0.1', '::1', 'localhost'}))):
        raise argparse.ArgumentTypeError('请输入 Incremind 的 HTTPS 根地址，本机回环可使用 HTTP')
    host = f'[{host}]' if ':' in host else host.encode('idna').decode('ascii')
    default_port = 443 if url.scheme == 'https' else 80
    suffix = f':{port}' if port is not None and port != default_port else ''
    return f'{url.scheme}://{host}{suffix}'


def same_origin(page, origin):
    return not page.is_closed() and page.url.startswith(origin + '/')


def open_site_login(page):
    response = page.goto(SITE + '/explore', wait_until='domcontentloaded')
    if not same_origin(page, SITE) or urlsplit(page.url).path != '/explore':
        return response
    entry = page.get_by_role('button', name='登录', exact=True).filter(visible=True).first
    qr = page.locator('.qrcode-img').filter(visible=True).first
    try:
        entry.or_(qr).first.wait_for(timeout=6000)
        if same_origin(page, SITE) and urlsplit(page.url).path == '/explore' and not qr.is_visible():
            entry.click(timeout=3000)
    except TimeoutError:
        return response
    return response


def capture_login(page):
    profile = page.locator('a[href*="/user/profile/"]').filter(
        has=page.get_by_text('我', exact=True), visible=True,
    ).first
    deadline = monotonic() + WAIT_SECONDS
    while not page.is_closed() and monotonic() < deadline:
        if any(same_origin(page, origin) for origin in SITE_ORIGINS) and profile.is_visible():
            sessions = {cookie['value'] for cookie in page.context.cookies(SITE + '/')
                        if cookie['name'] == 'web_session' and cookie['value'] and not cookie.get('partitionKey')}
            if sessions:
                cookies = [
                    {key: cookie[key] for key in ('name', 'value', 'domain', 'path', 'expires')}
                    for cookie in page.context.cookies()
                    if cookie['domain'] in COOKIE_DOMAINS and cookie['value'] and not cookie.get('partitionKey')
                ]
                content = json.dumps(cookies, ensure_ascii=True, separators=(',', ':'))
                if not 1 <= len(cookies) <= 200 or len(content.encode('utf-8')) > 65536:
                    raise LoginError('小红书登录态超出 Incremind 导入限制。')
                if any(cookie['name'] == 'web_session' and cookie['value'] in sessions for cookie in cookies):
                    return content
        page.wait_for_timeout(800)
    raise LoginError('小红书登录未确认。请在官网完成验证，并停留在显示个人入口的页面。')


def import_login(page, origin, content):
    field = page.get_by_label('小红书 Cookie', exact=True)
    page.get_by_text('小红书', exact=True).wait_for(timeout=WAIT_SECONDS * 1000)
    if not same_origin(page, origin):
        raise LoginError('Incremind 页面地址已变化。')
    if not field.is_visible():
        page.get_by_text('小红书', exact=True).click()
    with page.expect_response(lambda reply: reply.url == origin + SAVE_PATH and reply.request.method == 'PUT',
                              timeout=WAIT_SECONDS * 1000) as pending:
        # 在目标文档内核对来源和草稿，凭据仍由用户点击原有导入按钮提交。
        prepared = field.evaluate('''(input, data) => {
          if (location.origin !== data.origin || input.value || input.disabled || input.type !== 'password') return false;
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, data.content);
          input.dispatchEvent(new Event('input', { bubbles: true }));
          return true;
        }''', {'origin': origin, 'content': content})
        if not prepared:
            raise LoginError('无法准备导入。请核对 Incremind 地址及当前输入。')
        print('请在 Incremind 窗口核对当前账号，点击导入。', flush=True)
    response = pending.value
    if response.status == 409:
        raise LoginError('Incremind 登录设置已更新。请重新运行工具核对后导入。')
    if response.status != 200:
        raise LoginError(f'Incremind 未保存登录态，HTTP {response.status}。')
    submitted, saved = response.request.post_data_json, response.json()
    if (not isinstance(submitted, dict) or submitted.get('content') != content
            or type(submitted.get('expected_revision')) is not int or not isinstance(saved, dict)
            or saved.get('platform') != 'xiaohongshu' or saved.get('saved') is not True
            or type(saved.get('revision')) is not int or saved['revision'] <= submitted['expected_revision']):
        raise LoginError('Incremind 未确认保存本次登录态。')


def close_app_session(page, origin):
    if not same_origin(page, origin):
        return
    logout = page.get_by_role('button', name='退出登录', exact=True)
    try:
        if not logout.is_visible():
            return
        with page.expect_response(lambda reply: reply.url == origin + '/api/v2/devices/logout'
                                  and reply.request.method == 'POST', timeout=5000) as pending:
            logout.click(timeout=3000)
        if pending.value.status in {200, 401}:
            return
    except Error:
        pass
    print('临时 Incremind 会话退出未确认，可在设置的设备页核对。', file=sys.stderr)


def run(origin, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False, channel=channel)
        try:
            platform = browser.new_context(accept_downloads=False)
            website = platform.new_page()
            open_site_login(website)
            print('请在小红书官网完成扫码或验证。页面未显示二维码时，点击登录。', flush=True)
            content = capture_login(website)
            platform.close()

            app = browser.new_context(accept_downloads=False, service_workers='block').new_page()
            app.set_default_timeout(8000)
            app.goto(origin + SETTINGS, wait_until='domcontentloaded')
            print('请在新窗口登录要接收小红书登录态的 Incremind 账号。', flush=True)
            try:
                import_login(app, origin, content)
            finally:
                close_app_session(app, origin)
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description='在电脑浏览器登录小红书并导入 Incremind。')
    parser.add_argument('--server', required=True, type=server_origin, help='Incremind 的 HTTPS 根地址')
    parser.add_argument('--browser', choices=('msedge', 'chrome', 'chromium'),
                        default='msedge' if sys.platform == 'win32' else 'chromium')
    args = parser.parse_args()
    if os.environ.get('PWDEBUG', '0') != '0' or os.environ.get('DEBUG'):
        parser.error('请关闭 Playwright 调试日志后运行登录工具')
    try:
        run(args.server, None if args.browser == 'chromium' else args.browser)
    except LoginError as error:
        print(error, file=sys.stderr)
    except TimeoutError:
        print('等待浏览器或导入响应超时。请先在 Incremind 核对保存状态。', file=sys.stderr)
    except (Error, ValueError):
        print('浏览器登录或导入未完成。请检查浏览器、网络及 Incremind 设置。', file=sys.stderr)
    except KeyboardInterrupt:
        print('已退出登录工具。', file=sys.stderr)
    else:
        print('小红书登录态已保存到 Incremind。')
        return 0
    return 1


if __name__ == '__main__':
    sys.exit(main())
