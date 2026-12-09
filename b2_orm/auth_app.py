"""B3-2 · 注册 / 登录 / 受保护接口

启动：
    cd ~/dev/ai-learning/b2_orm
    ../.venv/bin/python -m uvicorn auth_app:app --port 8000 --reload

流程：
    ① POST /register  {"name","email","password"}   → 建用户（存 bcrypt 哈希）
    ② POST /login     {"email","password"}          → 返回 JWT
    ③ GET  /me        带上 Authorization: Bearer <JWT>
"""
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import TOKEN_EXPIRE_MINUTES, create_token, decode_token, hash_password, verify_password
from db import SessionLocal
from models import User

app = FastAPI(title="B3-2 · 认证")


# ==================== 依赖 ====================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """从 Authorization: Bearer <token> 里解析出用户"""
    # ① 有没有带
    if not authorization:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "没带 token",
                            headers={"WWW-Authenticate": "Bearer"})

    # ② 格式对不对
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "格式应该是 'Bearer <token>'")

    # ③ token 有效吗
    try:
        payload = decode_token(parts[1])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token 已过期")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token 无效")

    # ④ 用户还在吗
    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户不存在")
    return user


# ==================== 请求/响应模型 ====================
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    email: str = Field(pattern=r".*@.*")
    password: str = Field(min_length=6, max_length=72)     # bcrypt 最多 72 字节
    city: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = TOKEN_EXPIRE_MINUTES * 60


class MeOut(BaseModel):
    id: int
    name: str
    email: str | None
    city: str | None

    model_config = {"from_attributes": True}


# ==================== 接口 ====================
@app.post("/register", status_code=201, summary="注册")
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    exists = db.scalar(select(User).where(User.email == payload.email))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "这个邮箱已经注册了")

    u = User(
        name=payload.name,
        email=payload.email,
        city=payload.city,
        password_hash=hash_password(payload.password),      # ⭐ 只存哈希
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"id": u.id, "name": u.name, "email": u.email}


@app.post("/login", response_model=TokenOut, summary="登录，拿 JWT")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == payload.email))

    # ⚠️ 用户不存在 和 密码错 要返回【同样的】消息
    #    否则攻击者能靠错误信息判断"这个邮箱注册过没有"
    if u is None or not verify_password(payload.password, u.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "邮箱或密码不对")

    return TokenOut(access_token=create_token(u.id))


@app.get("/me", response_model=MeOut, summary="看自己的信息（要 token）")
def me(user: User = Depends(get_current_user)):
    return user


@app.get("/public", summary="不需要登录")
def public():
    return {"msg": "谁都能看"}
