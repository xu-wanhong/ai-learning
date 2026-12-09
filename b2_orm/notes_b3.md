# 阶段 B3 · 流式 + 安全

2026-12-09 · macOS · FastAPI 0.162 / pyjwt 2.15.1 / bcrypt 5.1.0

> **B3 是"让服务能上线"的五个必备件：**
> **流式（体验）+ 认证（谁）+ 限流（防刷）+ 日志（能查）+ 安全头（防打）。**
>
> **那个南京的岗位职责第 4 条写的"API/SDK 封装、流式输出"，B3-1 就是。**

---

## 一、环境

### 装的包

```bash
cd ~/dev/ai-learning
uv add pyjwt bcrypt        # B3-2 认证
```

**实测**：`pyjwt 2.15.1` + `bcrypt 5.1.0`

**⚠️ 清华镜像 403 的老坑**：

```bash
UV_DEFAULT_INDEX=https://pypi.org/simple uv add pyjwt bcrypt
```

### 依赖的容器

```bash
docker start mysql-dev redis-dev
```

### B3 新增的文件

```
b2_orm/
├── stream_app.py          ← B3-1 SSE 流式
├── auth.py                ← B3-2 密码哈希 + JWT
├── auth_app.py            ← B3-2 注册/登录/受保护接口
├── rate_limit.py          ← B3-3 三种限流算法
├── ratelimit_app.py       ← B3-3 限流中间件
├── log_config.py          ← B3-4 JSON 日志配置
├── logging_app.py         ← B3-4 日志中间件
├── security_headers.py    ← B3-5 安全头定义
└── security_app.py        ← B3-5 安全头中间件
```

---

## 二、B3-1 · SSE 流式接口

### Day 37 学的 vs 今天

| | Day 37 | B3-1 |
|---|---|---|
| **数据来源** | **`asyncio.sleep` 假数据** | **MySQL 真实数据** |
| **session 管理** | 不用 | **自己开、自己关** |
| **断线检测** | 没有 | **`CancelledError`** |

### 三个接口

| 接口 | 干什么 | 真实场景 |
|---|---|---|
| **`GET /users/stream`** | **流式返回用户列表** | 列表逐条加载 |
| **`GET /users/{uid}/summary`** | **逐字输出** | **⭐ AI 打字机效果** |
| **`GET /task/stream`** | **上报进度** | 文档入库进度条 |

### ⭐⭐ 关键点 1：流式接口**不能**用 `Depends(get_db)`

```python
# ❌ 错
@app.get("/users/stream")
async def s(db: Session = Depends(get_db)):
    async def gen():
        ...
    return StreamingResponse(gen(), ...)
```

**问题**：

```
接口 return StreamingResponse(gen())
   ↓
FastAPI 立刻返回响应头（200 + text/event-stream）
   ↓
⚠️ 依赖的 finally 可能在这里就执行了 → db 关了
   ↓
生成器才开始 yield —— 但 db 已经关了
```

**正确做法：生成器内部自己开自己关**

```python
async def gen():
    db = SessionLocal()
    try:
        users = db.scalars(select(User).order_by(User.id)).all()
        ...
    finally:
        db.close()
```

### ⭐⭐ 关键点 2：断线检测用 `CancelledError`（**`is_disconnected()` 不生效**）

**我最初的写法（实测不生效）**：

```python
for i, u in enumerate(users, 1):
    if await request.is_disconnected():
        print("客户端断开")
        return
    yield sse(...)
```

**插桩实测**：

```
[gen] i=1 is_disconnected=False
[gen] i=2 is_disconnected=False
[gen] i=3 is_disconnected=False
[gen] ⚠️ CancelledError（被取消了）        ← ⭐ 真正的信号
[gen] finally 执行
```

**正确的写法**：

```python
async def gen():
    db = SessionLocal()
    try:
        ...
        for i, u in enumerate(users, 1):
            if await request.is_disconnected():       # ① 能抓到的部分情况
                return
            yield sse({...})
            await asyncio.sleep(0.3)
        yield sse({"event": "done"})

    except asyncio.CancelledError:                    # ② 主要靠这个
        print("[stream] 客户端断开（CancelledError）→ 停止生成")
        raise                                         # ⚠️ 必须 re-raise
    finally:
        db.close()
```

**实测（`curl --max-time 0.8`）**：

```
[stream] 客户端断开（CancelledError）→ 停止生成
[stream] db 已关闭
```

**⚠️ 为什么必须 `raise`**：

**`CancelledError` 不是"错误"，是"取消信号"。** 吞掉它会让 asyncio 以为任务正常结束，可能资源泄漏。

**⭐ 为什么这个很重要（AI 场景）**：

**用户关了浏览器，但模型还在生成 → 你还在付 token 的钱。**
**有断线检测 → 立刻停 → 不花冤枉钱。**

### 关键点 3：先用完数据库，再关，再流式

```python
@app.get("/users/{uid}/summary")
async def user_summary(uid: int):
    async def gen():
        db = SessionLocal()
        try:
            u = db.get(User, uid)
            text = f"{u.name} 来自{u.city}，今年 {u.age} 岁。"    # ← 数据取完
        finally:
            db.close()                                            # ← 立刻关

        for ch in text:                  # ← 流式过程不需要数据库
            yield sse({"event": "token", "ch": ch})
            await asyncio.sleep(0.05)
        yield sse("[DONE]")
```

**为什么**：**一个 SSE 连接可能挂 30 秒，一直开着 db 会占满连接池。**

### 响应头三件套

```python
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",      # ⭐ 告诉 nginx 别缓冲
}
```

**实测响应头**：

```
Content-Type: text/event-stream; charset=utf-8
X-Accel-Buffering: no
Transfer-Encoding: chunked
```

### 实测（带时间戳，证明真流式）

```
 0.05s  data: {"event": "start", "total": 6}
 0.05s  data: {"event": "user", "index": 1, "id": 1, "name": "tom", "city": "北京"}
 0.35s  data: {"event": "user", "index": 2, "id": 2, "name": "rose", ...}
 0.65s  data: {"event": "user", "index": 3, "id": 3, "name": "jack", ...}
 0.95s  data: {"event": "user", "index": 4, ...}
 1.25s  data: {"event": "user", "index": 5, ...}
 1.55s  data: {"event": "user", "index": 6, ...}
 1.85s  data: {"event": "done", "count": 6}
```

**每 0.3 秒一条** —— 不是攒完一起发。

### 逐字输出实测

```
 0.02s  第1个字: 't'
 0.07s  第2个字: 'o'
 0.12s  第3个字: 'm'
 ...
 0.88s  [DONE]
 完整文本: tom 来自北京，今年 25 岁。
```

**每 0.05 秒一个字** —— **这就是 ChatGPT 的"打字机"效果。**

### 启动 + 测试

```bash
cd ~/dev/ai-learning/b2_orm
../.venv/bin/python -m uvicorn stream_app:app --port 8000 --reload
```

```bash
curl -N "http://127.0.0.1:8000/users/stream"          # 列表流
curl -N "http://127.0.0.1:8000/users/1/summary"       # 逐字
curl -N "http://127.0.0.1:8000/task/stream?steps=4"   # 进度
curl -N --max-time 0.8 "http://127.0.0.1:8000/users/stream"   # 断线
```

**⚠️ `curl` 必须加 `-N`**（禁用缓冲），否则会"等 2 秒一起出来"。

---

## 三、B3-2 · 认证（bcrypt + JWT）

### 三件事

| 要解决 | 用什么 |
|---|---|
| **① 密码不能明文存** | **bcrypt 慢哈希** |
| **② 登录后怎么"记住"你** | **JWT token** |
| **③ 怎么保护接口** | **`Depends`** |

### 加 `password_hash` 列（走 Alembic，复习 B2-4）

```bash
# ① models.py 加列
password_hash: Mapped[str | None] = mapped_column(String(100))

# ② autogenerate
../.venv/bin/alembic revision --autogenerate -m "add password_hash to users"

# ③ ⚠️ 审查！它又想删 big / accounts
# ④ upgrade
../.venv/bin/alembic upgrade head
```

**实测（这次做对了）**：

```
Running upgrade 07526c299e4d -> fa21bad8767d, add password_hash to users
current: fa21bad8767d (head)

SHOW COLUMNS FROM users LIKE 'password_hash';
  password_hash   varchar(100)   YES

SHOW TABLES;                ← ⭐ 6 张表都在（big/accounts 没被删）
  accounts / alembic_version / articles / big / users
```

### `auth.py` —— 密码哈希

```python
import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:                      # 挡住 None 和 ""
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:                  # hashed 不是合法 bcrypt 格式
        return False
```

### bcrypt 哈希长什么样（实测）

```
$2b$12$LDupEKUiQYMUy9TtEhOO1u  QULIM4oEMX4...
└┬─┘└┬┘└──────────┬──────────┘ └────┬────┘
算法 成本        22 字符的盐        31 字符的哈希
```

**共 60 个字符。**

### ⭐ 为什么用 bcrypt 而不是 sha256

**实测：bcrypt 一次哈希 170 毫秒。**

| | sha256 | **bcrypt** |
|---|---|---|
| 一次耗时 | **1 微秒** | **170 毫秒（慢 17 万倍）** |
| 攻击者每秒能试 | **100 万次** | **约 6 次** |
| 8 位密码暴力破解 | **几分钟** | **几万年** |

**"慢"是故意的** —— **登录 170ms 用户感觉不到，但攻击者慢 1 亿倍。**

### ⭐ 加盐：同密码两次哈希不同（实测）

```python
h1 = hash_password("secret123")   # $2b$12$LDupEKUiQYMUy9TtEhOO1uQULIM4oEMX4...
h2 = hash_password("secret123")   # $2b$12$.4Fk9NneFhk19soC6TmCPu9ksv5uDxGPB...
h1 == h2                          # → False
```

**但都能验证通过**：

```
verify_password('secret123', h1)  → True
verify_password('secret123', h2)  → True
verify_password('wrong', h1)      → False
```

**好处**：**攻击者不能预计算"彩虹表"** —— 每个用户的盐不同。

### `verify_password` 五种情况（实测）

| 调用 | 返回 |
|---|---|
| `verify_password('secret123', h)` | **True** |
| `verify_password('secret124', h)` | **False** |
| `verify_password('secret123', None)` | **False**（`if not hashed` 挡住） |
| `verify_password('secret123', '')` | **False** |
| `verify_password('secret123', 'not-a-hash')` | **False**（`ValueError` 被 catch） |

### `auth.py` —— JWT

```python
import jwt


def create_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),                    # ⚠️ 必须是字符串
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
        "iat": datetime.now(timezone.utc),      # ⚠️ timezone.utc 不能省
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
```

### JWT 三段（实测解码）

```
段数: 3
header:    {"alg": "HS256", "typ": "JWT"}
payload:   {"sub": "27", "exp": 1796460662, "iat": 1796457062}
signature: Q9BfH8jEn1bVll2bqvoL...（用 SECRET_KEY 签的）
```

| 段 | 内容 | 明文吗 |
|---|---|---|
| **header** | **算法** | ✅ 明文 |
| **payload** | **谁（`sub`）、过期（`exp`）、签发（`iat`）** | ✅ **明文！** |
| **signature** | **HMAC 签名** | —— |

### ⚠️⚠️ 最重要认知：**payload 是明文，不是加密**

**任何人都能 base64 解码看 payload** —— **上面那段就是我自己解的。**

| ❌ 绝不能放 | ✅ 可以放 |
|---|---|
| **密码** | **用户 id** |
| **手机号 / 身份证** | **角色（admin/user）** |
| **任何隐私** | **过期时间** |

> **JWT 只保证"没被篡改"（签名），不保证"看不见"（明文）。**

### 篡改会怎样（实测）

**用错密钥签一个 `sub=1`（冒充 tom）**：

```
篡改后的 token 访问 /me → [401] {"detail":"token 无效"}
```

**因为签名对不上** —— **攻击者不知道 `SECRET_KEY`。**

### 三种异常（实测）

| 情况 | 异常 | 返回 |
|---|---|---|
| **篡改 payload** | **`jwt.InvalidSignatureError`** | **401 token 无效** |
| **过期** | **`jwt.ExpiredSignatureError`** | **401 token 已过期** |
| **乱写** | **`jwt.InvalidTokenError`** | **401 token 无效** |

**⚠️ 两个都是 `InvalidTokenError` 的子类** —— **`except` 顺序必须从具体到宽泛**：

```python
try:
    payload = decode_token(token)
except jwt.ExpiredSignatureError:         # ← 先写（更具体）
    raise HTTPException(401, "token 已过期")
except jwt.InvalidTokenError:             # ← 后写（兜底）
    raise HTTPException(401, "token 无效")
```

### `auth_app.py` 四个接口

| 行 | 接口 | 说明 |
|---|---|---|
| 93 | **`POST /register`** | 注册（201） |
| 111 | **`POST /login`** | 登录，返回 JWT |
| 123 | **`GET /me`** | **受保护** |
| 128 | **`GET /public`** | 公开 |

### 数据模型（**自己写的，不是 FastAPI 自带**）

```python
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    email: str = Field(pattern=r".*@.*")
    password: str = Field(min_length=6, max_length=72)     # bcrypt 上限 72 字节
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
```

**⚠️ 分层**：

| 谁提供的 | 名字 |
|---|---|
| **FastAPI** | `FastAPI` / `Depends` / `Header` / `HTTPException` / `status` |
| **Pydantic** | **`BaseModel` / `Field`** |
| **你自己** | **`RegisterIn` / `LoginIn` / `TokenOut` / `MeOut`** |

**FastAPI 不自带任何业务模型** —— 它只提供"机制"。

### `get_current_user` 四道关

```python
def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    # ① 有没有带
    if not authorization:
        raise HTTPException(401, "没带 token", headers={"WWW-Authenticate": "Bearer"})

    # ② 格式对不对
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(401, "格式应该是 'Bearer <token>'")

    # ③ token 有效吗
    try:
        payload = decode_token(parts[1])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token 已过期")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "token 无效")

    # ④ 用户还在吗
    user = db.get(User, int(payload["sub"]))     # ⚠️ sub 是 str，要转 int
    if user is None:
        raise HTTPException(401, "用户不存在")
    return user
```

**实测四道关**：

```
不带 token                   → [401] 没带 token
Authorization: <token>       → [401] 格式应该是 'Bearer <token>'
Bearer abc.def.ghi           → [401] token 无效
过期的 token                 → [401] token 已过期
正确的 token                 → [200] {"id":27,...}
```

**为什么必须第 ④ 步**：**token 无状态，签发后 60 分钟内一直有效，不管你删没删用户。**

### ⭐⭐ 登录失败必须返回**同样的消息**

```python
# ✅ 正确
if u is None or not verify_password(payload.password, u.password_hash):
    raise HTTPException(401, "邮箱或密码不对")
```

```python
# ❌ 错误（会被"用户枚举"）
if u is None:
    raise HTTPException(404, "用户不存在")
if not verify_password(...):
    raise HTTPException(401, "密码错")
```

**攻击者能这样探测**：

```
试 a@x.com → "用户不存在"  → 没注册
试 b@x.com → "密码错"      → 注册过了 ✅ 记下来
```

**这叫「用户枚举漏洞」（User Enumeration）。**

### 实测：数据库里存的是什么

```sql
SELECT id, name, email, LEFT(password_hash, 30) FROM users WHERE email='test@example.com';
```

```
id  name      email             哈希前30位
27  测试用户  test@example.com   $2b$12$563Bf5fovtQ4BZF9c7HMo.T
```

**✅ 没有明文密码。**

### ⚠️ `SECRET_KEY` 我这次没做对

**我写的**：

```python
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
```

**pyjwt 直接警告**：

```
InsecureKeyLengthWarning: The HMAC key is 18 bytes long,
which is below the minimum recommended length of 32 bytes for SHA256.
```

| 问题 | 后果 |
|---|---|
| **18 字节 < 32 字节** | 签名强度不够 |
| **默认值写在代码里** | **推到 GitHub 全世界都知道** |

**正确做法**：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```python
SECRET_KEY = os.environ["SECRET_KEY"]      # ← 不给默认值，没有就报错
```

> **"不给默认值"是故意的** —— **宁可启动失败，也不要静默用弱密钥上线。**

### 启动 + 测试

```bash
cd ~/dev/ai-learning/b2_orm
../.venv/bin/python -m uvicorn auth_app:app --port 8000 --reload
```

```bash
# 注册
curl -X POST -H "Content-Type: application/json" \
  -d '{"name":"测试用户","email":"test@example.com","password":"secret123","city":"南京"}' \
  http://127.0.0.1:8000/register

# 登录拿 token
TOKEN=$(curl -s -X POST -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"secret123"}' \
  http://127.0.0.1:8000/login | python3 -c "import json,sys;print(json.load(sys.stdin)['access_token'])")

# 用 token
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/me
```

**测试账号**：`test@example.com` / `secret123`

---

## 四、B3-3 · 限流

### 三种算法

#### ① 固定窗口（Fixed Window）

```python
def fixed_window(key: str, limit: int, window: int = 60):
    pipe = r.pipeline()
    pipe.incr(key)
    pipe.ttl(key)
    count, ttl = pipe.execute()

    if ttl < 0:
        r.expire(key, window)
        ttl = window

    if count > limit:
        return False, 0, ttl
    return True, limit - count, ttl
```

**实测（限 5 次 / 10 秒）**：

```
第1次: 放行=True  剩余=4
第2次: 放行=True  剩余=3
第3次: 放行=True  剩余=2
第4次: 放行=True  剩余=1
第5次: 放行=True  剩余=0
第6次: 放行=False ❌ 429
第7次: 放行=False ❌ 429
```

#### ⚠️⚠️ 固定窗口的致命问题：临界点双倍流量

**实测（限 5 次 / 3 秒）**：

```
t= 0.0s  打 1 次 → ✅           ← 窗口从这开始，到 t=3.0 结束
t= 2.8s  窗口末尾再打 4 次 → ✅  （累计 5 次，到上限）
t= 3.1s  窗口2开头立刻打 5 次 → ✅ 全过（计数归零了）
```

**→ 在 0.5 秒内通过了 `4 + 5 = 9` 次** —— **限制是 5，超出 4 次。**

#### ② 滑动窗口（Sliding Window）

```python
def sliding_window(key: str, limit: int, window: int = 60):
    now = time.time()

    pipe = r.pipeline()
    pipe.zremrangebyscore(key, 0, now - window)    # 清掉窗口外的
    pipe.zcard(key)                                 # 数窗口内
    pipe.zadd(key, {f"{now}": now})                 # 记录这次
    pipe.expire(key, window + 1)
    _, count, _, _ = pipe.execute()

    if count >= limit:
        r.zrem(key, f"{now}")
        return False, 0, window
    return True, limit - count - 1, window
```

**同样的临界点实测**：

```
t= 2.8s  窗口末尾打 4 次 → ✅ 全过（累计 5）
t= 3.1s  立刻再打 5 次：
         第1次 → ✅
         第2~5次 → ❌ 429
```

**→ 0.5 秒内只放 `5` 次** —— **精确。**

#### ③ 令牌桶（Token Bucket）—— **生产最常用**

```python
def token_bucket(key: str, limit: int, window: int = 60):
    now = time.time()
    rate = limit / window

    data = r.hgetall(key)
    tokens = float(data.get("tokens", limit))
    last = float(data.get("last", now))

    tokens = min(limit, tokens + (now - last) * rate)     # 按时间补充

    if tokens < 1:
        r.hset(key, mapping={"tokens": tokens, "last": now})
        return False, 0, int((1 - tokens) / rate) + 1

    tokens -= 1
    r.hset(key, mapping={"tokens": tokens, "last": now})
    return True, int(tokens), window
```

**实测（5 个 / 10 秒 = 0.5 个/秒）**：

```
第1次: 放行=True  桶里剩=4
...
第5次: 放行=True  桶里剩=0
第6次: 放行=False ❌ 429（约 2s 后再试）
```

**⭐ 好处：允许"突发"** —— 平时攒满 5 个，一次点 5 下全过。

**真人操作本来就是突发的** —— 体验比"严格限制"好。

### 三种算法对比

| | 固定窗口 | 滑动窗口 | 令牌桶 |
|---|---|---|---|
| **复杂度** | ⭐ | ⭐⭐ | ⭐⭐⭐ |
| **内存** | **1 个数** | **每请求 1 条** | **2 个数** |
| **精确度** | ❌ 临界点问题 | ✅ 精确 | ✅ 平滑 |
| **允许突发** | ❌ | ❌ | ✅ |
| **临界点实测** | **9 次（限制 5）** | **5 次** | 平滑 |
| **适合** | 粗略保护 | **登录/支付** | **API 网关（主流）** |

### 中间件实现

```python
LIMIT = 5
WINDOW = 10

SKIP_PATHS = {"/docs", "/redoc", "/openapi.json", "/favicon.ico"}


def client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()          # 取第一个
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path in SKIP_PATHS:
        return await call_next(request)

    ip = client_ip(request)
    key = f"rl:{ip}:{request.url.path}"           # ⭐ IP + 路径

    allowed, remain, ttl = sliding_window(key, LIMIT, WINDOW)

    headers = {
        "X-RateLimit-Limit": str(LIMIT),
        "X-RateLimit-Remaining": str(max(remain, 0)),
        "X-RateLimit-Reset": str(ttl),
    }

    if not allowed:
        headers["Retry-After"] = str(ttl)
        return JSONResponse(
            status_code=429,
            content={"detail": f"请求太频繁，{ttl} 秒后再试"},
            headers=headers,
        )

    response = await call_next(request)
    response.headers.update(headers)
    return response
```

### 实测

```
第1次: [200]  remaining=4  reset=10
第2次: [200]  remaining=3
第3次: [200]  remaining=2
第4次: [200]  remaining=1
第5次: [200]  remaining=0
第6次: [429]  {"detail":"请求太频繁，10 秒后再试（限制 5 次 / 10 秒）"}
第7次: [429]
```

**第 6 次的完整响应头**：

```
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 5
x-ratelimit-remaining: 0
x-ratelimit-reset: 10
retry-after: 10
```

### 三个设计要点

| 要点 | 说明 |
|---|---|
| **`key = f"rl:{ip}:{path}"`** | **按 IP + 路径分别计数** —— 实测 `/other` 不受 `/hello` 影响 |
| **`SKIP_PATHS`** | **`/docs` 必须白名单** —— 实测连打 7 次全 200 |
| **`X-Forwarded-For`** | **nginx 后 `request.client.host` 永远是 127.0.0.1** |

**实测 Redis 里存了什么**：

```
KEYS rl:*
  rl:127.0.0.1:/hello
  rl:127.0.0.1:/other

ZCARD rl:127.0.0.1:/hello
  5          ← 窗口内 5 条时间戳
```

**11 秒后自动恢复**：

```
再打一次: 200       ← 10 秒窗口过了
```

### ⚠️ 坑

| # | 坑 | 后果 |
|---|---|---|
| **1** | **`/docs` 没白名单** | **自己点两下就被锁** |
| **2** | **nginx 后 `request.client.host`** | **所有人同一个 IP → 一起被限** |
| **3** | **高估 `X-Forwarded-For`** | **可伪造**（只信任自己的代理） |
| **4** | **按 IP 限流 = 公司共用一个 IP** | **一个人刷爆，全公司遭殃** |
| **5** | **Redis 挂了没兜底** | **限流报错 → 整个服务 500** |

**坑 5 修法**：

```python
try:
    allowed, remain, ttl = sliding_window(key, LIMIT, WINDOW)
except redis.RedisError:
    allowed, remain, ttl = True, LIMIT, WINDOW     # fail-open
```

| 策略 | 含义 | 适合 |
|---|---|---|
| **fail-open** | Redis 挂了就不限流 | 一般接口 |
| **fail-close** | Redis 挂了全拒绝 | **登录/支付** |

### 生产用现成库：`slowapi`

```bash
uv add slowapi
```

```python
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter


@app.get("/hello")
@limiter.limit("5/minute")          # ← 一行搞定
def hello(request: Request):
    return {"msg": "hello"}
```

**自己写是为了懂原理；真实项目用 `slowapi`。**

---

## 五、B3-4 · 结构化日志

### `print` 的 6 个问题

| # | 问题 | 后果 |
|---|---|---|
| 1 | 没有时间戳 | 不知道什么时候 |
| 2 | 没有等级 | 分不清正常/错误 |
| 3 | 不能关掉 | 生产也照打 |
| 4 | 不能过滤 | 几万行找 ERROR 靠肉眼 |
| 5 | 不能轮转 | **日志撑爆磁盘** |
| 6 | 格式随便写 | **机器没法分析** |

### `logging` 四件套

```
logger          ← logger.info(...)
   ├─ handler 1 ← 输出到文件
   └─ handler 2 ← 输出到终端

每个 handler 有 formatter ← 决定长什么样
```

| 概念 | 作用 |
|---|---|
| **`Logger`** | **谁在打**（有名字，可分级） |
| **`Handler`** | **打到哪**（文件/终端/网络） |
| **`Formatter`** | **长什么样** |
| **`Level`** | **什么级别才打** |

### 五个等级

| 等级 | 数值 | 什么时候用 |
|---|---|---|
| `DEBUG` | 10 | 调试细节（**生产关掉**） |
| **`INFO`** | 20 | **正常事件** |
| **`WARNING`** | 30 | **能继续但有隐患**（404） |
| **`ERROR`** | 40 | **出错了但服务还在** |
| `CRITICAL` | 50 | 服务要挂了 |

**实测（`LOG_LEVEL=ERROR`）**：

```
日志条数: 1
  [ERROR] user_not_found
↑ 只有 ERROR，INFO/WARNING 全被过滤
```

### `JsonFormatter` —— 一行一条 JSON

```python
class JsonFormatter(logging.Formatter):
    SENSITIVE = {"password", "password_hash", "token", "access_token",
                 "authorization", "secret", "api_key"}

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),        # ⚠️ 不是 record.msg
        }
        # 合并 extra={...}，跳过标准库字段
        for k, v in record.__dict__.items():
            if k in ("name", "msg", "args", "levelname", "levelno", "pathname",
                     "filename", "module", "exc_info", "exc_text", "stack_info",
                     "lineno", "funcName", "created", "msecs", "relativeCreated",
                     "thread", "threadName", "processName", "process",
                     "taskName", "message"):
                continue
            data[k] = "***" if k.lower() in self.SENSITIVE else v

        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)

        return json.dumps(data, ensure_ascii=False, default=str)
```

### 为什么用 JSON 而不是普通文本

| | 普通文本 | **JSON** |
|---|---|---|
| 人看 | ✅ | 🟡 |
| **机器分析** | ❌ 要写正则 | ✅ `json.loads` |
| **统计 QPS/错误率** | 很难 | 一行代码 |
| **接入 ELK/Loki** | 要配规则 | ✅ 开箱即用 |

> **生产标准：一行一条 JSON（JSON Lines / ndjson）。**

### 逐行要点

| 代码 | 要点 |
|---|---|
| **`datetime.now(timezone.utc)`** | **必须 UTC** —— 多机时间才对得上 |
| **`.isoformat(timespec="milliseconds")`** | 统一格式，精确到毫秒 |
| **`record.getMessage()`** | **不是 `record.msg`** —— 要合并 `%s` 参数 |
| **跳过 22 个标准字段** | **不跳过会多 21 个噪音字段**（`pathname`/`thread`/...） |
| **`k.lower() in SENSITIVE`** | **大小写都脱敏** |
| **`ensure_ascii=False`** | **中文原样**（否则 `\u4f60\u597d`，grep 不到） |
| **`default=str`** | **`datetime` 等不会报 `TypeError`** |

### `record.getMessage()` 的重要性（实测）

```python
lg.info("用户 %s 查询了 %s", "tom", "/users/1")
```

| 属性 | 值 |
|---|---|
| `record.msg` | **`'用户 %s 查询了 %s'`**（还是模板！） |
| `record.args` | `('tom', '/users/1')` |
| **`record.getMessage()`** | **`'用户 tom 查询了 /users/1'`** ✅ |

### 脱敏实测

```
password        -> '***'      脱敏
Password        -> '***'      脱敏      ← 大写也命中
PASSWORD        -> '***'      脱敏
password_hash   -> '***'
token           -> '***'
access_token    -> '***'
authorization   -> '***'
secret          -> '***'
api_key         -> '***'
email           -> 'VALUE'    原样
```

### ⚠️ 坑：`extra` 不能覆盖标准库键名

**实测**：

```python
lg.info("x", extra={"name": "tom"})
```

```
KeyError: "Attempt to overwrite 'name' in LogRecord"
```

**`name` / `msg` / `args` / `levelname` / `module` / `created` / `thread` / `process` 等都不能用。**

**→ 用 `user_name` 而不是 `name`。**

### `RotatingFileHandler` —— 日志轮转

```python
fh = logging.handlers.RotatingFileHandler(
    LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
)
```

| 参数 | 意思 |
|---|---|
| **`maxBytes=10MB`** | 到 10MB 换文件 |
| **`backupCount=5`** | 最多保留 5 个旧文件（总共 50MB） |
| **`encoding="utf-8"`** | **⚠️ 不写中文乱码** |

**实测（把上限改成 2KB）**：

```
写完 40 条（6000 字节）
产生文件: rot.log(668B) / rot.log.1(2004B) / rot.log.2(2004B) / rot.log.3(1994B)
```

### ⭐ `request_id` —— 把一次请求的日志串起来

```python
@app.middleware("http")
async def log_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()

    logger.info("request_start", extra={
        "request_id": req_id,
        "method": request.method,
        "path": request.url.path,
    })

    response = await call_next(request)

    cost = (time.perf_counter() - t0) * 1000
    level = logger.warning if response.status_code >= 400 else logger.info
    level("request_end", extra={
        "request_id": req_id,
        "status": response.status_code,
        "cost_ms": round(cost, 2),
    })
    response.headers["X-Request-Id"] = req_id
    return response
```

### 实测日志（4 个请求）

```json
{"ts":"...","level":"INFO","msg":"request_start","request_id":"647d5362ff9d","method":"GET","path":"/hello"}
{"ts":"...","level":"INFO","msg":"hello_called"}
{"ts":"...","level":"INFO","msg":"request_end","request_id":"647d5362ff9d","status":200,"cost_ms":1.08}
{"ts":"...","level":"INFO","msg":"request_start","request_id":"8e17c19ed378","path":"/users/5"}
{"ts":"...","level":"INFO","msg":"request_end","request_id":"8e17c19ed378","status":200,"cost_ms":0.97}
{"ts":"...","level":"INFO","msg":"request_start","request_id":"b2bb66249a2e","path":"/users/999"}
{"ts":"...","level":"ERROR","msg":"user_not_found","uid":999}
{"ts":"...","level":"WARNING","msg":"request_end","request_id":"b2bb66249a2e","status":404,"cost_ms":0.5}
{"ts":"...","level":"INFO","msg":"request_start","request_id":"421a496c5508","path":"/login"}
{"ts":"...","level":"INFO","msg":"login_attempt","email":"a@b.com","password":"***"}
{"ts":"...","level":"INFO","msg":"request_end","request_id":"421a496c5508","status":200,"cost_ms":0.94}
```

**四个亮点**：

| 亮点 | 看哪里 |
|---|---|
| 时间戳（UTC + 毫秒） | `ts` |
| **分级** | `level`: INFO / WARNING / ERROR |
| **request_id 串联** | `647d5362ff9d` 出现 2 次 |
| **密码脱敏** | `"password":"***"` |

### ⭐ `status >= 400` 自动升级为 WARNING

```python
level = logger.warning if response.status_code >= 400 else logger.info
level("request_end", extra={...})
```

**实测**：

```
GET /hello     → [INFO]    status=200
GET /users/999 → [WARNING] status=404     ← 自动升级
```

**为什么**：**大量 404 可能意味着有人在扫你的接口。**

### `logger.exception` 自动带堆栈

```python
try:
    response = await call_next(request)
except Exception as e:
    logger.exception("request_failed", extra={"request_id": req_id})
    raise
```

| 方法 | 带堆栈吗 |
|---|---|
| `logger.error("xxx")` | ❌ |
| **`logger.exception("xxx")`** | ✅ **自动带 `exc_info=True`** |

**`exception()` 只能在 `except` 块里用。**

### ⚠️ 坑：重复 handler

```python
def setup_logging():
    logger = logging.getLogger("app")
    logger.addHandler(fh)          # ← 每次调用都加一个
    return logger
```

**某些框架/模块导入时会再次调用 → 同一条日志打 N 遍。**

**修法**：

```python
logger.handlers.clear()           # ← 先清空
logger.setLevel(LOG_LEVEL)
```

### ⚠️ 缺陷：只有传了 `extra` 的日志才带 `request_id`

**实测**：

```python
logger.info("hello_called")       # ← 没传 extra
```

```json
{"ts":"...","msg":"hello_called"}     ← 没有 request_id
```

**改进：用 `contextvars` + `Filter` 自动注入**

```python
import contextvars

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True
```

**中间件里 `request_id_var.set(req_id)`** —— **所有日志自动带上。**

### 启动 + 查看

```bash
cd ~/dev/ai-learning/b2_orm
../.venv/bin/python -m uvicorn logging_app:app --port 8000 --reload
```

```bash
curl http://127.0.0.1:8000/hello
curl http://127.0.0.1:8000/users/999

cat logs/app.log                                   # 看日志
grep '"level": "ERROR"' logs/app.log               # 只看错误
grep "<request_id>" logs/app.log                   # 抓一次请求的全部
```

---

## 六、B3-5 · 安全响应头

### 你现在的状况（实测 main.py）

```
HTTP/1.1 200 OK
date: ...
server: uvicorn                    ← ⚠️ 暴露技术栈
content-length: 107
content-type: application/json
```

**6 个安全头全部缺失。**

### 每个头防什么

| 头 | 防什么 | 值 | 不加会被怎么打 |
|---|---|---|---|
| **`X-Content-Type-Options`** | **MIME 嗅探** | **`nosniff`** | **上传的 .txt 被当 HTML 执行（XSS）** |
| **`X-Frame-Options`** | **点击劫持** | **`DENY`** | **被透明 iframe 嵌套 → 骗用户点击** |
| **`Content-Security-Policy`** | **XSS** | **`default-src 'self'`** | **评论里注入 `<script>` 偷 cookie** |
| **`Strict-Transport-Security`** | **SSL 剥离** | **`max-age=31536000`** | **公共 WiFi 劫持首次 http 访问** |
| **`Referrer-Policy`** | **URL 泄漏** | **`no-referrer`** | **内网路径/token 通过 Referer 泄漏给外站** |
| **`Permissions-Policy`** | **硬件 API 滥用** | **`geolocation=(), ...`** | **XSS 后偷偷开摄像头** |

### 点击劫持的具体攻击

```
① 攻击者做一个页面，用透明 iframe 嵌你的网站
   <iframe src="https://yourbank.com/transfer" style="opacity:0">
② 上面放"点击领奖"按钮（位置正好在你的"确认转账"上）
③ 用户点"领奖" → 实际点了"确认转账"
```

### CSP 指令（API 版）

```
default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'
```

| 指令 | 意思 |
|---|---|
| **`default-src 'self'`** | 所有资源只能来自自己域名 |
| **`frame-ancestors 'none'`** | 谁都不能用 iframe 嵌我（XFO 的新版） |
| **`base-uri 'self'`** | 不许改 `<base>` 标签 |
| **`form-action 'self'`** | 表单只能提交到自己域名 |

### ⭐ 为什么要两套 CSP（API vs HTML）

**API 用严格版**：

```
default-src 'self'
```

**HTML 页面要放松**：

```
script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net
```

**如果给 HTML 用 API 那套严格 CSP → 前端全白屏**，浏览器报：

```
Refused to execute inline script because it violates CSP
```

**所以按 `content-type` 区分**：

```python
is_html = response.headers.get("content-type", "").startswith("text/html")
headers = build_security_headers(request, is_https)
if is_html:
    headers["Content-Security-Policy"] = CSP_HTML
```

### ⚠️ `'unsafe-inline'` 是妥协

**它让内联脚本能跑，但也削弱了 XSS 防护。**

**真实项目应该用 `nonce` 或 `hash`** —— 给每个合法脚本发随机令牌，
攻击者注入的脚本没令牌 → 被拒。

### HSTS 只在 HTTPS 下发

```python
proto = request.headers.get("x-forwarded-proto", request.url.scheme)
is_https = proto == "https"

if is_https:
    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
```

**实测（带 `X-Forwarded-Proto: https`）**：

```
strict-transport-security: max-age=31536000; includeSubDomains
```

**不带（普通 http）**：**没有这个头** ✅

**⚠️ `request.url.scheme` 在 nginx 后永远是 `http`** —— 要看 `X-Forwarded-Proto`。

### 删掉 `Server` 头

**两种方式**：

```bash
# ① uvicorn 参数（最简单）
uvicorn app:app --no-server-header
```

```python
# ② 中间件（更可控）
for risky in ("server", "x-powered-by", "x-aspnet-version"):
    if risky in response.headers:
        del response.headers[risky]
```

### ⚠️ 坑：`MutableHeaders` 没有 `pop()`

**我实测撞到的**：

```python
response.headers.pop("server", None)
```

```
AttributeError: 'MutableHeaders' object has no attribute 'pop'
```

**正确写法**：

```python
for risky in ("server", "x-powered-by", "x-aspnet-version"):
    if risky in response.headers:
        del response.headers[risky]
```

### 实测结果

**API 接口**：

```
HTTP/1.1 200 OK
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
content-security-policy: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'
referrer-policy: no-referrer
permissions-policy: geolocation=(), microphone=(), camera=()
cross-origin-opener-policy: same-origin
cross-origin-resource-policy: same-origin
```

**✅ 7 个头，没有 `server`。**

**HTML 页面**：

```
content-security-policy: default-src 'self'; script-src 'self' 'unsafe-inline'
    https://cdn.jsdelivr.net; ...
```

**✅ 允许内联脚本。**

### 生产：nginx 加还是应用层加

**方案 A：应用层**（你现在这样）

- ✅ 代码里能看到
- ❌ 每个请求过一遍 Python 中间件

**方案 B：nginx**（更常见）

```nginx
server {
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Content-Security-Policy "default-src 'self'" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    server_tokens off;
}
```

**⚠️ `always` 很重要** —— **不加的话 4xx/5xx 响应不带这些头**，而错误响应恰恰最需要防护。

**真实项目通常"nginx + 应用层"双保险。**

### 验证工具

- **securityheaders.com** —— 输入网址，打分
- **observatory.mozilla.org** —— Mozilla 检测

```bash
curl -s -D - -o /dev/null http://127.0.0.1:8000/api/hello \
  | grep -iE "x-content|x-frame|content-security|referrer|permissions|strict-transport"
```

---

## 七、坑汇总（B3 全部）

### B3-1 SSE

| # | 坑 | 后果 |
|---|---|---|
| **1** | **流式接口用 `Depends(get_db)`** | **stream 到一半 db 已关** |
| **2** | **以为 `is_disconnected()` 能检测断线** | **实测不生效** → 用 `CancelledError` |
| **3** | **`except CancelledError` 不 `raise`** | 吞掉取消信号 |
| **4** | **忘了 `X-Accel-Buffering: no`** | **线上被 nginx 攒成一批** |
| 5 | SSE 里 `\n` 只写一个 | 浏览器把多条粘一起 |
| 6 | **流式中一直开着 db** | **连接池被占满** |

### B3-2 认证

| # | 坑 | 后果 |
|---|---|---|
| **7** | **存明文密码** | 数据库泄露 = 全用户沦陷 |
| **8** | **登录错误信息区分"邮箱不存在"/"密码错"** | **用户枚举漏洞** |
| **9** | **JWT payload 放隐私** | **明文可见** |
| **10** | **`SECRET_KEY` 硬编码 + <32 字节** | 签名可被伪造 |
| **11** | **不查"用户还在吗"** | 删了用户 token 还能用 |
| 12 | 用 `sha256` 存密码 | 彩虹表秒破 |
| 13 | bcrypt 密码超 72 字节 | 被截断 |
| 14 | `except` 顺序反了 | 过期情况被 `InvalidTokenError` 吃掉 |

### B3-3 限流

| # | 坑 | 后果 |
|---|---|---|
| **15** | **`/docs` 没白名单** | **自己点两下被锁** |
| **16** | **nginx 后用 `request.client.host`** | **所有人同一 IP** |
| **17** | **`X-Forwarded-For` 可伪造** | 绕过限流 |
| **18** | **按 IP（公司共用）** | 一人刷爆全公司遭殃 |
| **19** | **Redis 挂了没兜底** | 整个服务 500 |
| 20 | 固定窗口用在安全接口 | 临界点能刷 2 倍 |

### B3-4 日志

| # | 坑 | 后果 |
|---|---|---|
| **21** | **`encoding="utf-8"` 没写** | **中文乱码** |
| **22** | **忘了 `handlers.clear()`** | **同一条日志打 N 遍** |
| **23** | **log 了密码/token** | 安全事件 |
| **24** | **用 `logger.error` 不是 `exception`** | 没堆栈 |
| **25** | **`DEBUG` 开着上生产** | 日志爆炸 + 泄漏 |
| **26** | **没设 `maxBytes`** | **日志撑爆磁盘** |
| **27** | **`extra` 用了 `name`/`msg` 等** | **`KeyError: Attempt to overwrite`** |

### B3-5 安全头

| # | 坑 | 后果 |
|---|---|---|
| **28** | **`MutableHeaders` 没有 `pop()`** | **`AttributeError`** |
| **29** | **HSTS 加在 HTTP 上** | 浏览器忽略 |
| **30** | **HTML 用严格 CSP** | **前端白屏** |
| **31** | `X-Frame-Options: ALLOW-FROM` | **现代浏览器不支持** |
| 32 | 忘了 `--no-server-header` | 暴露 `server: uvicorn` |

---

## 八、B3 新增文件清单

```
b2_orm/
├── stream_app.py           ← B3-1：3 个 SSE 接口
├── auth.py                 ← B3-2：hash_password / verify_password / create_token / decode_token
├── auth_app.py             ← B3-2：/register /login /me /public
├── rate_limit.py           ← B3-3：fixed_window / sliding_window / token_bucket
├── ratelimit_app.py        ← B3-3：限流中间件
├── log_config.py           ← B3-4：JsonFormatter + setup_logging
├── logging_app.py          ← B3-4：日志中间件
├── security_headers.py     ← B3-5：build_security_headers + CSP_API/CSP_HTML
├── security_app.py         ← B3-5：安全头中间件
└── logs/                   ← B3-4：日志输出目录（.gitignore 里要排除）
```

**⚠️ `logs/` 目录要加进 `.gitignore`**（日志不该进仓库）。

---

## 九、启动命令（每个 app 单独跑）

```bash
cd ~/dev/ai-learning/b2_orm

# B3-1 流式
../.venv/bin/python -m uvicorn stream_app:app --port 8000 --reload

# B3-2 认证
../.venv/bin/python -m uvicorn auth_app:app --port 8000 --reload

# B3-3 限流
../.venv/bin/python -m uvicorn ratelimit_app:app --port 8000 --reload

# B3-4 日志
../.venv/bin/python -m uvicorn logging_app:app --port 8000 --reload

# B3-5 安全头（注意 --no-server-header）
../.venv/bin/python -m uvicorn security_app:app --port 8000 --reload --no-server-header
```

**⚠️ 同一个端口只能跑一个 app。**

---

## 十、B3 五个块在真实项目里的位置

```
请求进来
   ↓
【B3-3 限流】     ← 太频繁直接 429
   ↓
【B3-5 安全头】   ← 先加响应头（后面所有响应都带）
   ↓
【B3-4 日志】     ← 记录开始
   ↓
【B3-2 认证】     ← 验 token，拿到 user
   ↓
业务逻辑（B2 的 ORM + Redis）
   ↓
【B3-1 流式】     ← 需要流式的话，StreamingResponse
   ↓
【B3-4 日志】     ← 记录结束 + 耗时
   ↓
【B3-5 安全头】   ← 补上响应头
```

**B4 会把它们全部串成一条链。**

---

## 十一、还没搞懂的

1. **SSE 和 WebSocket 该选哪个？** 双向通信必须 WebSocket 吗？
2. **JWT 过期后怎么无感刷新？** refresh token 怎么设计？
3. **限流的 key 用"用户 ID"时**，未登录用户怎么办？
4. **`slowapi` 内部用的是哪种算法？** 和我的滑动窗口一样吗？
5. **`contextvars` 在 asyncio 里为什么能"每个请求独立"？**
6. **日志量太大时**，采样（只记 1%）怎么做？
7. **CSP 的 `nonce` 具体怎么用？** 和后端模板怎么配合？
8. **HSTS 的 `preload`** 为什么"不可撤销"？
9. **分布式限流**（多台机器）用 Redis 够吗？要 Lua 脚本保证原子性吗？
10. **B4 综合项目该怎么组织这些中间件顺序？** 谁在最外层？
