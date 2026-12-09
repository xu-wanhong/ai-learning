"""B3-1 · SSE 流式接口（数据来自 MySQL）

为什么单独一个文件、不用 main.py 的 get_db？
    因为 StreamingResponse 的生成器在"响应开始之后"才逐个 yield，
    而 Depends(get_db) 的 finally 可能在流结束前就执行了。
    所以流式接口里【自己开 session、自己关】最安全。

启动：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn stream_app:app --port 8000 --reload

测试：
    curl -N "http://127.0.0.1:8000/users/stream"
    curl -N "http://127.0.0.1:8000/users/1/summary"
    curl -N "http://127.0.0.1:8000/task/stream?steps=4"
"""
import asyncio
import json

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from db import SessionLocal
from models import User

app = FastAPI(title="B3-1 · SSE")

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",      # 告诉 nginx 不要缓冲
}


def sse(data) -> str:
    """SSE 格式：data: <内容> + 两个换行（少一个换行浏览器会糊在一起）"""
    if isinstance(data, str):
        return f"data: {data}\n\n"
    return f"data: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


# ==================== ① 流式返回用户列表（每 0.3 秒一个）====================
@app.get("/users/stream", summary="流式返回用户列表")
async def users_stream(request: Request):
    async def gen():
        db = SessionLocal()
        try:
            users = db.scalars(select(User).order_by(User.id)).all()
            total = len(users)
            yield sse({"event": "start", "total": total})

            for i, u in enumerate(users, 1):
                if await request.is_disconnected():
                    print(f"[stream] is_disconnected 检测到断开，第 {i} 个停止", flush=True)
                    return

                yield sse({
                    "event": "user",
                    "index": i,
                    "total": total,
                    "id": u.id,
                    "name": u.name,
                    "city": u.city,
                })
                await asyncio.sleep(1)

            yield sse({"event": "done", "count": total})

        except asyncio.CancelledError:
            # 客户端断开时，生成器会收到 CancelledError（实测这是真正的信号）
            print("[stream] 客户端断开（CancelledError）→ 停止生成", flush=True)
            raise
        finally:
            db.close()
            print("[stream] db 已关闭", flush=True)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


# ==================== ② 逐字输出（模拟 AI 打字机）====================
@app.get("/users/{uid}/summary", summary="流式输出用户简介（逐字）")
async def user_summary(uid: int):
    async def gen():
        # 先查库拿到文本，再关 session（流式过程中不需要数据库连接）
        db = SessionLocal()
        try:
            u = db.get(User, uid)
            if u is None:
                yield sse({"event": "error", "msg": f"用户 {uid} 不存在"})
                yield sse("[DONE]")
                return
            text = f"{u.name} 来自{u.city}，今年 {u.age} 岁。"
        finally:
            db.close()

        for ch in text:
            yield sse({"event": "token", "ch": ch})
            await asyncio.sleep(0.05)

        yield sse("[DONE]")

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


# ==================== ③ 长任务进度（上传文档 / 建索引的场景）====================
@app.get("/task/stream", summary="长任务进度流")
async def task_stream(steps: int = 5):
    async def gen():
        for i in range(1, steps + 1):
            yield sse({
                "event": "progress",
                "step": i,
                "total": steps,
                "percent": round(i / steps * 100),
            })
            await asyncio.sleep(0.3)
        yield sse({"event": "done"})

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)
