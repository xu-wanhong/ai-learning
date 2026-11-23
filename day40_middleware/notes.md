# Day 40 · 中间件 + CORS

2026-11-23 · macOS · FastAPI 0.162.0

> **阶段 A 的最后一天。**
>
> **两个东西都跟"每个请求"有关：**
> **中间件 = 每个请求都经过的一道关卡**
> **CORS = 允许别的网站调用你的接口**

---

## 一、中间件是什么

**比喻：公司前台。**

```
来访者（请求）
   ↓
【前台登记】← 中间件在这里
   ↓
具体部门（你的接口函数）
   ↓
【前台记录离开时间】← 中间件也在这
   ↓
来访者（响应）
```

**常见的中间件用途**：

| 用途 | 例子 |
|---|---|
| **记日志** | 谁在什么时候请求了什么 |
| **计时** | 这个请求花了多久 |
| **加响应头** | 请求 ID、版本号、耗时 |
| **鉴权** | 全局检查 token |
| **压缩** | gzip |
| **限流** | 同一 IP 每分钟最多几个请求 |

---

## 二、最小写法

```python
import time
from fastapi import FastAPI, Request

app = FastAPI()


@app.middleware("http")
async def timer(request: Request, call_next):
    t0 = time.perf_counter()                    # ① 请求进来，按下秒表

    response = await call_next(request)         # ② 交给后面的接口处理

    cost_ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"   # ③ 加一个响应头
    return response
```

| 部分 | 意思 |
|---|---|
| **`@app.middleware("http")`** | 注册一个中间件 |
| **`request`** | 进来的请求（能拿方法、路径、头） |
| **`call_next`** | **"把请求交给下一环"**（最后会到你写的接口函数） |
| **`await call_next(request)`** | **执行你的接口，拿回响应** |
| **`response.headers[...]`** | 在响应上加头 |

> ### ⭐ 关键理解
> **`await call_next(request)` 这一行【之前】= 请求进来时**
> **这一行【之后】= 响应出去前**

---

## 三、题1：三个响应头

```python
import time
import uuid
from fastapi import FastAPI, Request

app = FastAPI()


@app.middleware("http")
async def add_headers(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    cost_ms = (time.perf_counter() - t0) * 1000

    response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"          # 毫秒，1 位小数
    response.headers["X-Request-Id"] = uuid.uuid4().hex[:8]    # 8 位随机
    response.headers["X-Path"] = request.url.path              # 路径

    return response
```

**实测**：

```
x-cost-ms: 302.8
x-request-id: ad854ac2
x-path: /api/slow
```

---

## 四、⭐ 三个头的两个坑（**我自己写错过**）

### 坑 1：下划线 vs 连字符

```python
response.headers["x_cost_ms"] = ...      # ❌ 下划线
response.headers["X-Cost-Ms"] = ...      # ✅ 连字符
```

**HTTP 规范允许下划线，但很多中间件会丢弃它。**

> **nginx 默认配置 `underscores_in_headers off`** ——
> **带下划线的头会被直接扔掉。**
>
> **现象：本地 curl 能看到，部署到 nginx 后面就没了。**

### 坑 2：秒 vs 毫秒（**最隐蔽**）

```python
end = time.perf_counter() - t0           # 2.002264   ← 这是【秒】
response.headers["x_cost_ms"] = f"{end:.2f}"    # "2.00"
```

**头名说 `ms`（毫秒），值却是 2 秒** —— 别人看到会以为"这接口只要 2 毫秒"，**实际 2000 毫秒**。

```python
cost_ms = (time.perf_counter() - t0) * 1000     # ← 必须 × 1000
response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"    # "2000.3"
```

> **这种"名字和值不一致"的 bug 比直接报错危险** —— 因为它看起来完全正常。

**验证方法**：

```bash
curl -s -o /dev/null -w "真实: %{time_total}s\n" http://127.0.0.1:8000/api/slow
curl -s -i http://127.0.0.1:8000/api/slow | grep -i x-cost-ms
```

**两个数字应该对得上**（一个秒、一个毫秒）。

---

## 五、题2：一行日志

```python
from datetime import datetime


@app.middleware("http")
async def add_headers_and_log(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    cost_ms = (time.perf_counter() - t0) * 1000

    response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"
    response.headers["X-Request-Id"] = uuid.uuid4().hex[:8]
    response.headers["X-Path"] = request.url.path

    print(
        f"{datetime.now():%Y-%m-%d %H:%M:%S} | "
        f"{request.method} {request.url.path} | "
        f"{response.status_code} | "
        f"{cost_ms:.1f}ms",
        flush=True,
    )
    return response
```

**实测输出**（终端 A）：

```
2026-11-23 14:00:57 | GET /api/hello | 200 | 0.8ms
2026-11-23 14:00:58 | GET /api/slow | 200 | 302.0ms
2026-11-23 14:00:58 | GET /nothing | 404 | 0.2ms
```

### 时间格式

| 符号 | 意思 |
|---|---|
| `%Y` | 四位年份 |
| `%m` | 月（01–12） |
| `%d` | 日（01–31） |
| `%H` | 时（00–23） |
| `%M` | 分 |
| `%S` | 秒 |

### `flush=True` 不能省

| 不加 | 加 |
|---|---|
| 内容攒在缓冲区，攒够才输出 | **立刻输出** |

**不加的现象**：**服务启动了，但半天看不到日志，然后一起冒出来。**

---

## 六、⭐ 题2 的隐藏坑：**500 的请求记不到**

### 现象

**加一个会炸的接口**：

```python
@app.get("/api/boom")
def boom():
    raise ValueError("故意炸一下")
```

**实测（不写 try/except）**：

```
日志里只有：
  ... | GET /api/hello | 200 | 0.7ms
  ... | GET /api/slow  | 200 | 301.9ms
  ... | GET /nothing   | 404 | 0.2ms
                                    ↑ 没有 /api/boom！

500 响应头：HTTP/1.1 500 Internal Server Error   ← 也没有 x-cost-ms
```

### 为什么

```python
response = await call_next(request)      # ← 接口抛 ValueError，这里【直接抛出去】
cost_ms = ...                            # ← 走不到
response.headers["X-Cost-Ms"] = ...      # ← 走不到
print(...)                               # ← 走不到
```

**接口一抛异常，中间件里 `call_next` 之后的代码全部跳过。**

> ### ⚠️ 后果
> **你最想记的"出错的请求"，恰恰记不到。**
> **日志里只有成功的请求 —— 那这个日志就没用了。**

### 修法：`try/except` 包住

```python
from fastapi.responses import JSONResponse


@app.middleware("http")
async def mw(request: Request, call_next):
    t0 = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception as e:
        print(f"[ERROR] {request.method} {request.url.path} 炸了: "
              f"{type(e).__name__}: {e}", flush=True)
        response = JSONResponse({"detail": "服务器内部错误"}, status_code=500)

    cost_ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Cost-Ms"] = f"{cost_ms:.1f}"
    print(f" ... {response.status_code} | {cost_ms:.1f}ms", flush=True)
    return response
```

**实测对比**：

```
A（不写 try/except）
  日志: [bad_mw] 记录了 /ok 0.9ms
  → 只有 /ok 被记录，/boom 没有！        ❌
  500 响应头: 没有 x-cost-ms              ❌

B（写了 try/except）
  [good_mw] 记录了 /ok 200 0.9ms
  [good_mw] /boom 炸了: ValueError: 故意炸
  [good_mw] 记录了 /boom 500 0.4ms       ✅ 记到了
  500 响应头: x-cost-ms: 0.4             ✅ 有
```

---

## 七、CORS 是什么（**你一定会撞上**）

### 现象

**前端在 `http://localhost:3000`，后端在 `http://127.0.0.1:8000`。**

**前端 `fetch` 后端 → 浏览器控制台报红**：

```
Access to fetch at 'http://127.0.0.1:8000/api/hello'
from origin 'http://localhost:3000' has been blocked by CORS policy:
No 'Access-Control-Allow-Origin' header is present on the requested resource.
```

**但终端 `curl` 同一个地址 → 完全正常。**

### 为什么

**浏览器的「同源策略」**：

> **一个网站的页面，不能随便读另一个网站的数据。**
> **除非那个网站明确说"我允许你"。**

**这个"允许"就是 CORS 响应头。**

| 谁 | 行为 |
|---|---|
| **浏览器** | **拦**（严格） |
| **curl / Python 脚本** | **不拦**（它们不是浏览器） |

> ### ⭐ 这就是为什么"curl 能通，浏览器报 CORS"
> **不是接口坏了，是浏览器不让。**

### ⭐⭐ 最重要的认知

**CORS 关掉时，服务器【照常返回数据】**：

```
带 Origin: http://localhost:3000  → （无 access-control-allow-origin）
响应体 → {"msg":"你好","CORS":"关"}
↑ 服务器照常返回数据，只是没给许可头
```

**浏览器收到了数据，但拒绝交给页面。**

> **拦截发生在【浏览器】里，不在服务器上。**
> **在 Network 面板能看到 Response 有数据 —— 这就是最好的证明。**

---

## 八、CORS 怎么配

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",        # React 默认
        "http://localhost:5173",        # Vite 默认
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)
```

| 配置 | 作用 | 不配会怎样 |
|---|---|---|
| **`allow_origins`** | **白名单：哪些网站能读我的响应** | 所有跨域请求被拦 |
| **`allow_methods`** | 允许 HTTP 方法 | 默认只允许 GET → POST 被拦 |
| **`allow_headers`** | 允许请求携带的头 | **发 JSON 会被拦**（`Content-Type` 不是"简单头"） |

> **`allow_headers=["*"]` 很重要** ——
> **前端发 `Content-Type: application/json` 时不加这个会被预检拦掉。**

### 实测

```
① 允许的 Origin
  http://localhost:3000 → access-control-allow-origin: http://localhost:3000  ✅
  http://localhost:5173 → access-control-allow-origin: http://localhost:5173  ✅

② 不允许的 Origin
  http://127.0.0.1:3000 → （无头）
  http://evil.com       → （无头）
  http://localhost:8080 → （无头）

③ OPTIONS 预检（四种方法都放行）
  GET/POST/PUT/DELETE → 200 + access-control-allow-methods: GET, POST, PUT, DELETE

④ 没配的方法 PATCH → 400 Bad Request
```

---

## 九、⚠️ `localhost` ≠ `127.0.0.1`

**浏览器把这两个当成不同的网站。**

```python
allow_origins=["http://localhost:3000"]
```

```
前端在 http://localhost:3000   → ✅ 能调
前端在 http://127.0.0.1:3000   → ❌ 被拦（虽然连的是同一个服务）
```

**最稳的写法**——两个都配上：

```python
allow_origins=[
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
```

---

## 十、题4：用环境变量开关 CORS

```python
import os

ENABLE_CORS = os.getenv("ENABLE_CORS", "1") == "1"

if ENABLE_CORS:
    app.add_middleware(CORSMiddleware, allow_origins=[...], ...)
    print(">>> CORS 已开启", flush=True)
else:
    print(">>> CORS 已关闭（前端会报错，这是故意的）", flush=True)
```

**用法**：

```bash
ENABLE_CORS=1 uvicorn app:app --port 8000     # 正常
ENABLE_CORS=0 uvicorn app:app --port 8000     # 看报错
```

### 为什么用环境变量而不是注释代码

| | 注释代码 | 环境变量 |
|---|---|---|
| 切换 | 改文件 + 重启 | **一行命令** |
| 忘改回来 | 容易 | **不会** |
| `--reload` 不生效 | 有时 | 不影响 |

### ⚠️ `ENABLE_CORS=true` 看着像开，其实是关

| 你写的 | `getenv` 得到 | `== "1"` | 结果 |
|---|---|---|---|
| `ENABLE_CORS=1` | `"1"` | **True** | ✅ 开 |
| `ENABLE_CORS=0` | `"0"` | False | ❌ 关 |
| **`ENABLE_CORS=true`** | **`"true"`** | **False** | **❌ 关（和以为的相反）** |
| `ENABLE_CORS=`（空） | `""` | False | ❌ 关 |
| `ENABLE_CORS=" 1"`（带空格） | `" 1"` | False | ❌ 关 |

**字符串比较是逐字符比的**，`"true"` 和 `"1"` 完全不同。

**更宽容的写法**：

```python
ENABLE_CORS = os.getenv("ENABLE_CORS", "1").lower() in ("1", "true", "yes", "on")
```

---

## 十一、中间件 vs `Depends`（**别混**）

| | 中间件 | `Depends` |
|---|---|---|
| 作用范围 | **所有请求** | 只有用了它的接口 |
| 能不能改响应 | ✅ 能加头 | ❌ 只能返回数据 |
| 能不能拿到响应 | ✅ | ❌ |
| 适合 | **日志、计时、CORS、限流** | **鉴权、分页、数据库连接** |

**简单记**：

> **"每个请求都要做的" → 中间件**
> **"某些接口才需要的" → Depends**

---

## 十二、其他坑

| # | 坑 | 后果 |
|---|---|---|
| 1 | **`allow_origins=["*"]` + `allow_credentials=True`** | **浏览器直接报错**（规范禁止） |
| 2 | 中间件顺序是**反向的** | 后 `add_middleware` 的在外层 |
| 3 | 中间件里抛异常 | **所有请求 500** |
| 4 | 中间件里读 `request.body()` | **接口就读不到了**（body 一次性） |
| 5 | `CORSMiddleware` 不在最外层 | 可能失效 |

### 坑 2 详解

```python
app.add_middleware(A)      # 后注册
app.add_middleware(B)      # 先执行

# 执行顺序：B（外层）→ A（内层）→ 你的接口
```

> **后加的在外层** —— 和直觉相反。
> **这也是为什么 `CORSMiddleware` 通常写在所有 `add_middleware` 的最后。**

---

## 十三、生产环境怎么写（**别照抄 `["*"]`**）

```python
import os

ALLOWED = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**为什么不用 `["*"]`**：

| 用 `["*"]` | 后果 |
|---|---|
| 任何网站都能调你的接口 | **别人可以拿你的接口做坏事** |
| 同时开 `allow_credentials=True` | **浏览器直接报错** |

---

## 十四、命令速查

```bash
cd ~/dev/ai-learning/day40_middleware

# 终端 A：后端
../.venv/bin/python -m uvicorn app:app --port 8000 --reload

# 终端 B：前端页面
../.venv/bin/python -m http.server 3000

# 看三个头
curl -s -i http://127.0.0.1:8000/api/slow | grep -iE "x-cost|x-request|x-path"

# 看 CORS（允许的）
curl -s -i -H "Origin: http://localhost:3000" http://127.0.0.1:8000/api/hello | grep -i access-control

# 看 CORS（不允许的，应该没输出）
curl -s -i -H "Origin: http://evil.com" http://127.0.0.1:8000/api/hello | grep -i access-control

# 看预检
curl -s -i -X OPTIONS -H "Origin: http://localhost:3000" \
     -H "Access-Control-Request-Method: DELETE" \
     http://127.0.0.1:8000/api/hello | grep -i access-control

# 关掉 CORS 看报错
ENABLE_CORS=0 ../.venv/bin/python -m uvicorn app:app --port 8000
```

**浏览器**：

| 地址 | 说明 |
|---|---|
| `http://127.0.0.1:8000/page` | 同源页面（不跨域） |
| `http://localhost:3000/page.html` | **跨域页面（走 CORS）** |

---

## 十五、还没搞懂的

1. 中间件能不能只对某些路径生效（不想给静态文件也加头）？
2. `BaseHTTPMiddleware`（`@app.middleware("http")` 用的）和纯 ASGI 中间件有什么区别？性能差多少？
3. CORS 预检结果浏览器缓存 10 分钟（`max-age: 600`），改了配置为什么要清缓存？
4. 限流中间件一般用什么算法（令牌桶 / 滑动窗口）？
5. 生产环境用 nginx 配 CORS，还是 FastAPI 配？两者都配会怎样？
