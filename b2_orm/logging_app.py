"""B3-4 · 带结构化日志的接口

启动：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn logging_app:app --port 8000 --reload

日志会写到 logs/app.log（JSON，一行一条）
"""
import time
import uuid

from fastapi import FastAPI, HTTPException, Request

from log_config import logger

app = FastAPI(title="B3-4 · 结构化日志")


@app.middleware("http")
async def log_middleware(request: Request, call_next):
    # 每个请求一个 request_id，把一次请求的所有日志串起来
    req_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    request.state.request_id = req_id
    t0 = time.perf_counter()

    logger.info(
        "request_start",
        extra={
            "request_id": req_id,
            "method": request.method,
            "path": request.url.path,
            "client_ip": request.client.host if request.client else None,
        },
    )

    try:
        response = await call_next(request)
    except Exception as e:
        cost = (time.perf_counter() - t0) * 1000
        logger.exception(
            "request_failed",
            extra={"request_id": req_id, "cost_ms": round(cost, 2),
                   "error_type": type(e).__name__},
        )
        raise

    cost = (time.perf_counter() - t0) * 1000
    level = logger.warning if response.status_code >= 400 else logger.info
    level(
        "request_end",
        extra={
            "request_id": req_id,
            "status": response.status_code,
            "cost_ms": round(cost, 2),
        },
    )
    response.headers["X-Request-Id"] = req_id
    return response


@app.get("/hello", summary="正常接口")
def hello():
    logger.info("hello_called")
    return {"msg": "hello"}


@app.get("/users/{uid}", summary="可能返回 404")
def user(uid: int):
    if uid > 100:
        logger.error("user_not_found", extra={"uid": uid})
        raise HTTPException(404, "用户不存在")
    return {"id": uid, "name": "tom"}


@app.post("/login", summary="演示敏感字段脱敏")
async def login(payload: dict):
    # ⚠️ 千万别 log 密码！但就算你传进来，formatter 也会打码
    logger.info("login_attempt", extra={"email": payload.get("email"),
                                        "password": payload.get("password")})
    return {"ok": True}
