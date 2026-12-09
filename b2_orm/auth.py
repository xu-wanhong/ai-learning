"""B3-2 · 认证工具：密码哈希 + JWT

⚠️ 密码【绝不能】明文存数据库。
   bcrypt 是"慢哈希" —— 故意慢（约 100ms/次），让暴力破解不可能。
"""
import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

# 生产环境必须从环境变量读，而且不能是这种默认值
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60


# ==================== 密码 ====================
def hash_password(password: str) -> str:
    """明文 → 哈希字符串（存数据库用）"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str | None) -> bool:
    """明文 + 哈希 → 对不对"""
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# ==================== JWT ====================
def create_token(user_id: int) -> str:
    """签发一个 60 分钟有效的 token"""
    payload = {
        "sub": str(user_id),                                   # 谁
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
        "iat": datetime.now(timezone.utc),                     # 签发时间
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    """校验并解析 token；失败抛 jwt 的异常"""
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
