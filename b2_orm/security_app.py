"""B3-5 · 带安全响应头的应用

启动（注意 --no-server-header，别暴露 server: uvicorn）：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn security_app:app --port 8000 --reload --no-server-header

测试：
    curl -s -D - -o /dev/null http://127.0.0.1:8000/api/hello
"""
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from security_headers import CSP_HTML, build_security_headers

app = FastAPI(title="B3-5 · 安全响应头")


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)

    # 判断是不是 HTTPS（反向代理下看 X-Forwarded-Proto）
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    is_https = proto == "https"

    # 返回 HTML 的路径用宽松 CSP，API 用严格 CSP
    is_html = response.headers.get("content-type", "").startswith("text/html")
    headers = build_security_headers(request, is_https)
    if is_html:
        headers["Content-Security-Policy"] = CSP_HTML

    for k, v in headers.items():
        response.headers[k] = v

    # ⑧ 去掉泄漏技术栈的头
    #    ⚠️ Starlette 的 MutableHeaders 没有 pop()，要用 del + 判断
    for risky in ("server", "x-powered-by", "x-aspnet-version"):
        if risky in response.headers:
            del response.headers[risky]

    return response


@app.get("/api/hello", summary="API 接口（严格 CSP）")
def hello():
    return {"msg": "hello"}


@app.get("/page", response_class=HTMLResponse, summary="HTML 页面（宽松 CSP）")
def page():
    return """<!doctype html>
<meta charset="utf-8">
<title>安全头测试</title>
<h3>这个页面带宽松的 CSP（允许内联脚本）</h3>
<script>document.body.insertAdjacentHTML('beforeend', '<p>内联脚本执行了 ✅</p>');</script>
"""
