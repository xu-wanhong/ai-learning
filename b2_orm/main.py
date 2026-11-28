"""B2-6 · FastAPI + MySQL + Redis 整合

启动：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn main:app --port 8000 --reload

5 个接口：
    GET    /users/{uid}   查单个（带缓存 + 空值缓存）
    GET    /users         列表（带缓存）
    POST   /users         新建（清列表缓存）
    PUT    /users/{uid}   修改（清该用户缓存 + 列表缓存）
    DELETE /users/{uid}   删除（清该用户缓存 + 列表缓存）

⚠️ 写操作必须清缓存，否则会读到脏数据。
"""
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from cache import cache_del, cache_get, cache_set
from db import SessionLocal
from models import User
from schemas import UserCreate, UserOut

app = FastAPI(title="B2-6 · MySQL + Redis")


# ==================== 依赖：每请求一个 session ====================
def get_db():
    """用 yield：接口执行完（或抛异常）之后，finally 里一定会 close"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def to_dict(u: User) -> dict:
    """ORM 对象 → 可 JSON 序列化的 dict（字段要和 UserOut 保持一致）"""
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "age": u.age,
        "city": u.city,
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


# ==================== 查单个（cache-aside + 空值缓存）====================
@app.get("/users/{uid}", response_model=UserOut, summary="查用户（带缓存）")
def get_user(uid: int, db: Session = Depends(get_db)):
    key = f"user:{uid}"

    # ① 先查缓存
    data, hit = cache_get(key)
    if hit:
        if data is None:
            raise HTTPException(status_code=404, detail=f"用户 {uid} 不存在（缓存）")
        return data

    # ② 回源查库
    u = db.get(User, uid)
    if u is None:
        cache_set(key, None, ttl=60)          # ③ 缓存"不存在"，防穿透
        raise HTTPException(status_code=404, detail=f"用户 {uid} 不存在")

    # ③ 写缓存
    data = to_dict(u)
    cache_set(key, data, ttl=300)
    return data


# ==================== 列表（带缓存）====================
@app.get("/users", response_model=list[UserOut], summary="用户列表（带缓存）")
def list_users(db: Session = Depends(get_db)):
    key = "users:all"

    data, hit = cache_get(key)
    if hit:
        return data

    users = db.scalars(select(User).order_by(User.id)).all()
    data = [to_dict(u) for u in users]
    cache_set(key, data, ttl=60)
    return data


# ==================== 新建（清列表缓存）====================
@app.post("/users", response_model=UserOut, status_code=201, summary="新建用户")
def create_user(payload: UserCreate, db: Session = Depends(get_db)):
    u = User(**payload.model_dump())
    db.add(u)
    db.commit()
    db.refresh(u)                              # 拿自增 id / created_at

    cache_del("users:all")                     # ⭐ 列表变了，清列表缓存
    return u


# ==================== 修改（清该用户 + 列表缓存）====================
@app.put("/users/{uid}", response_model=UserOut, summary="改用户")
def update_user(uid: int, payload: UserCreate, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(status_code=404, detail=f"用户 {uid} 不存在")

    for k, v in payload.model_dump().items():
        setattr(u, k, v)
    db.commit()
    db.refresh(u)

    cache_del(f"user:{uid}", "users:all")       # ⭐ 两个都清
    return u


# ==================== 删除（清该用户 + 列表缓存）====================
@app.delete("/users/{uid}", summary="删用户")
def delete_user(uid: int, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(status_code=404, detail=f"用户 {uid} 不存在")

    db.delete(u)
    db.commit()

    cache_del(f"user:{uid}", "users:all")       # ⭐ 两个都清
    return {"deleted": uid}
