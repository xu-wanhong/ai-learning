"""B3-5 · 安全响应头中间件

每个头防的攻击不一样，注释里写了"不加会被怎么打"。
"""

# CSP：内容安全策略 —— 防 XSS
#   default-src 'self'   → 只允许加载自己域名的资源
#   frame-ancestors      → 谁能用 iframe 嵌我
CSP_API = "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"

# 如果是返回 HTML 的页面，要放松一点（允许内联样式/脚本才能跑前端）
CSP_HTML = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def build_security_headers(request, is_https: bool = False) -> dict:
    headers = {
        # ① 禁止浏览器"猜"MIME 类型
        #    不加：把 .txt 当 HTML 解析 → 上传的文件变 XSS 载体
        "X-Content-Type-Options": "nosniff",

        # ② 禁止被 iframe 嵌套
        #    不加：攻击者把你的页面嵌进他的站点 → 诱导用户点击（点击劫持）
        "X-Frame-Options": "DENY",

        # ③ 内容安全策略（现代浏览器主要靠这个防 XSS）
        "Content-Security-Policy": CSP_API,

        # ④ 控制 Referer 头带多少信息
        #    no-referrer：跨站时不带 referer（防止泄漏内部 URL）
        "Referrer-Policy": "no-referrer",

        # ⑤ 禁用敏感浏览器 API（摄像头/麦克风/定位）
        "Permissions-Policy": "geolocation=(), microphone=(), camera=()",

        # ⑥ 跨域隔离相关
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }

    # ⑦ HSTS：只在 HTTPS 下加（HTTP 下加了浏览器会忽略，但没必要发）
    #    不加：用户第一次用 http 访问 → 被中间人劫持
    if is_https:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return headers
