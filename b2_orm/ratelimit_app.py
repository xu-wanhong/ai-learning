"""B3-3 · 限流中间件（基于 Redis 滑动窗口）

启动：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn ratelimit_app:app --port 8000 --reload

测试（限 5 次 / 10 秒）：
    for i in $(seq 1 7); do curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8000/hello; done
    # → 200 200 200 200 200 429 429
"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from rate_limit import sliding_window

app = FastAPI(title="B3-3 · 限流")

LIMIT = 5
WINDOW = 10          # 秒

# 这些路径不限流（否则 /docs 会被自己的请求限死）
SKIP_PATHS = {"/docs", "/redoc", "/openapi.json", "/favicon.ico"}


def client_ip(request: Request) -> str:
    """取客户端 IP（注意反向代理的情况）"""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path in SKIP_PATHS:
        return await call_next(request)

    ip = client_ip(request)
    key = f"rl:{ip}:{request.url.path}"

    allowed, remain, ttl = sliding_window(key, LIMIT, WINDOW)

    # 不管放不放行，都带上"剩余额度"信息（客户端能自己限速）
    headers = {
        "X-RateLimit-Limit": str(LIMIT),
        "X-RateLimit-Remaining": str(max(remain, 0)),
        "X-RateLimit-Reset": str(ttl),
    }

    if not allowed:
        headers["Retry-After"] = str(ttl)          # 标准头：多少秒后再试
        return JSONResponse(
            status_code=429,
            content={"detail": f"请求太频繁，{ttl} 秒后再试（限制 {LIMIT} 次 / {WINDOW} 秒）"},
            headers=headers,
        )

    response = await call_next(request)
    response.headers.update(headers)
    return response


@app.get("/hello", summary="测试用接口")
def hello():
    return {"msg": "hello"}


@app.get("/other", summary="另一个接口（独立计数）")
def other():
    return {"msg": "other"}
