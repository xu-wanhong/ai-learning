"""B3-3 · 限流的三种算法（都基于 Redis）

① 固定窗口（Fixed Window）—— 最简单，但有"临界点双倍"问题
② 滑动窗口（Sliding Window）—— 用 sorted set，精确但占内存
③ 令牌桶（Token Bucket）—— 允许"突发"，实际最常用
"""
import time

import redis

r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True)


# ==================== ① 固定窗口 ====================
def fixed_window(key: str, limit: int, window: int = 60) -> tuple[bool, int, int]:
    """返回 (是否放行, 剩余次数, 窗口剩余秒数)

    做法：INCR 计数，第一次时设过期
    问题：窗口边界处，可能 2 秒内过 2 倍流量
    """
    pipe = r.pipeline()
    pipe.incr(key)
    pipe.ttl(key)
    count, ttl = pipe.execute()

    if ttl < 0:                      # 第一次（或过期了），设过期时间
        r.expire(key, window)
        ttl = window

    if count > limit:
        return False, 0, ttl
    return True, limit - count, ttl


# ==================== ② 滑动窗口 ====================
def sliding_window(key: str, limit: int, window: int = 60) -> tuple[bool, int, int]:
    """用 sorted set 存"每次请求的时间戳"，实时清掉窗口外的

    优点：没有临界点问题，任意 60 秒内都不会超
    缺点：每个请求要存一条记录（内存吃紧）
    """
    now = time.time()
    clear_before = now - window

    pipe = r.pipeline()
    pipe.zremrangebyscore(key, 0, clear_before)      # 清掉窗口外的
    pipe.zcard(key)                                  # 数窗口内还有几条
    pipe.zadd(key, {f"{now}": now})                  # 记录这次
    pipe.expire(key, window + 1)
    _, count, _, _ = pipe.execute()

    if count >= limit:                               # 注意：先数再加，所以 >=
        r.zrem(key, f"{now}")                        # 撤回刚才那条
        ttl = window
        return False, 0, ttl
    return True, limit - count - 1, window


# ==================== ③ 令牌桶 ====================
def token_bucket(key: str, limit: int, window: int = 60) -> tuple[bool, int, int]:
    """桶容量 = limit，每秒补充 limit/window 个令牌

    优点：允许突发（桶里攒着的令牌能一口气用掉）
    缺点：实现稍复杂
    """
    now = time.time()
    rate = limit / window                            # 每秒补几个

    data = r.hgetall(key)
    tokens = float(data.get("tokens", limit))
    last = float(data.get("last", now))

    # 按过去的时间补充令牌
    tokens = min(limit, tokens + (now - last) * rate)

    if tokens < 1:
        r.hset(key, mapping={"tokens": tokens, "last": now})
        r.expire(key, window * 2)
        need = int((1 - tokens) / rate) + 1
        return False, 0, need

    tokens -= 1
    r.hset(key, mapping={"tokens": tokens, "last": now})
    r.expire(key, window * 2)
    return True, int(tokens), window
