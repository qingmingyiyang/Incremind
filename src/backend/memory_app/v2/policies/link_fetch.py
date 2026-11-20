def v1():
    # 本机抓取失败后是否交给 DeepSeek 代抓，以及哪些错误码允许代抓。
    return {'remote_fallback': True,
            'fallback_on': ('link_fetch_failed', 'link_redirect_disallowed', 'unsupported_link_type')}
