import json
import redis

r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True)

NULL = "__NULL__"          # 空值哨兵


def cache_get(key: str):
    """返回 (值, 是否命中)"""
    v = r.get(key)
    if v is None:
        return None, False              # 没缓存
    if v == NULL:
        return None, True               # 缓存了"不存在"
    return json.loads(v), True


def cache_set(key: str, value, ttl: int = 300):
    if value is None:
        r.set(key, NULL, ex=min(ttl, 60))       # 空值只缓存 60 秒
    else:
        r.set(key, json.dumps(value, ensure_ascii=False, default=str), ex=ttl)


def cache_del(*keys: str):
    if keys:
        r.delete(*keys)