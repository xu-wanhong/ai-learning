"""Day 40 · 中间件 + CORS（题1 ~ 题4 合并版）

中间件做三件事：
    ① 加三个响应头（题1）：X-Cost-Ms / X-Request-Id / X-Path
    ② 打一行日志（题2）
    ③ try/except 兜住异常（不然 500 的请求记不到）

CORS 用环境变量开关（题3 + 题4）：
    ENABLE_CORS=1 uvicorn app:app --port 8000     ← 正常（默认）
    ENABLE_CORS=0 uvicorn app:app --port 8000     ← 看 CORS 报错

【两个终端】
终端 A（后端 8000）：
    cd ~/dev/ai-learning/day40_middleware
    ../.venv/bin/python -m uvicorn app:app --port 8000 --reload

终端 B（前端页面 3000）：
    cd ~/dev/ai-learning/day40_middleware
    ../.venv/bin/python -m http.server 3000

然后浏览器打开：
    同源页面（不跨域）  http://127.0.0.1:8000/page
    跨域页面（会走 CORS）http://localhost:3000/page.html
"""
import asyncio
import os
import time
import uuid
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="Day 40 · 中间件 + CORS")


# ==================== 中间件：三个头 + 一行日志 ====================
@app.middleware("http")
async def timer_and_log(request: Request, call_next):
    t0 = time.perf_counter()
    request_id = uuid.uuid4().hex[:8]

    # 用 try/except 包住：否则接口抛异常时，后面的代码全被跳过，
    # 结果就是「最容易出问题的请求反而没有日志」
    try:
        response = await call_next(request)
    except Exception as e:
        print(f"[ERROR] {request.method} {request.url.path} 炸了: "
              f"{type(e).__name__}: {e}", flush=True)
        response = JSONResponse({"detail": "服务器内部错误"}, status_code=500)

    cost_ms = (time.perf_counter() - t0) * 1000

    # ---------- 题1：三个响应头（注意用连字符，不要用下划线）----------
    response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"          # 毫秒，1 位小数
    response.headers["X-Request-Id"] = request_id             # 8 位随机
    response.headers["X-Path"] = request.url.path             # 路径

    # ---------- 题2：一行日志 ----------
    print(
        f"{datetime.now():%Y-%m-%d %H:%M:%S} | "
        f"{request.method} {request.url.path} | "
        f"{response.status_code} | "
        f"{cost_ms:.1f}ms",
        flush=True,
    )
    return response


# ==================== CORS：题3 + 题4 ====================
ALLOWED_ORIGINS = [
    "http://localhost:3000",       # React 默认 / 我们的测试页
    "http://127.0.0.1:3000",
    "http://localhost:5173",       # Vite 默认
    "http://127.0.0.1:5173",
]

ENABLE_CORS = os.getenv("ENABLE_CORS", "1") == "1"

if ENABLE_CORS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )
    print(f">>> CORS 已开启，允许: {ALLOWED_ORIGINS}", flush=True)
else:
    print(">>> CORS 已关闭（前端会报错，这是故意的）", flush=True)


# ==================== 接口 ====================
@app.get("/api/hello")
def hello():
    return {"msg": "你好", "CORS": "开" if ENABLE_CORS else "关"}


@app.get("/api/slow")
async def slow():
    await asyncio.sleep(0.3)
    return {"msg": "这个接口故意慢 0.3 秒"}


@app.get("/api/data")
def data():
    return {"items": [1, 2, 3], "note": "这是需要跨域才能拿到的数据"}


@app.get("/api/boom")
def boom():
    """故意抛异常，用来验证中间件的 try/except"""
    raise ValueError("故意炸一下")


# ==================== 同源页面（不跨域，用来对比）====================
@app.get("/page", response_class=HTMLResponse)
def page():
    return """<!doctype html>
<meta charset="utf-8">
<title>Day 40 · 同源页面</title>
<style>pre{background:#f5f5f5;padding:12px;border-radius:6px;white-space:pre-wrap}</style>
<h3>同源页面（这个页面就在 8000 端口上）</h3>
<p>调 <code>/api/hello</code> —— 同源，不受 CORS 管。</p>
<button onclick="ask()">调 /api/hello</button>
<pre id="out">点按钮 →</pre>
<script>
async function ask() {
  const r = await fetch('/api/hello');
  document.getElementById('out').textContent =
      '✅ 成功\n耗时头: ' + r.headers.get('x-cost-ms') + 'ms\n' +
      '请求 ID: ' + r.headers.get('x-request-id') + '\n\n' +
      JSON.stringify(await r.json(), null, 2);
}
</script>"""
