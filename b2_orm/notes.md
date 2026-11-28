# 阶段 B2 · ORM + 缓存

2026-11-27 · macOS · SQLAlchemy 2.1.9 / PyMySQL 2.x / Alembic 1.20.1 / redis-py 8.2.0 / Redis 7.4.12

> **B1 学的是"直接跟 MySQL 说 SQL"，B2 学的是"让 Python 替你说"。**
> **B2-5 开始，数据库前面加了一层 Redis —— 这是真实 AI 服务的标准结构。**

---

## 一、环境

### 装的包

```bash
cd ~/dev/ai-learning
uv add sqlalchemy pymysql     # ORM + MySQL 驱动
uv add alembic                # 数据库迁移
uv add redis                  # Redis 客户端
```

**⚠️ 环境坑**：清华镜像会返回 403。

```bash
# 报错
error: An index (https://pypi.tuna.tsinghua.edu.cn/simple) returned a 403 Forbidden error

# 修法：换官方源
UV_DEFAULT_INDEX=https://pypi.org/simple uv add sqlalchemy pymysql
```

### 两个容器

```bash
docker start mysql-dev redis-dev      # 重启电脑后
docker ps                             # 确认都在跑
```

| 容器 | 端口 | 版本 |
|---|---|---|
| `mysql-dev` | 3306 | MySQL 8.4.13 |
| `redis-dev` | 6379 | Redis 7.4.12 |

### 目录

```
b2_orm/
├── db.py          ← 数据库连接 + SessionLocal
├── models.py      ← ORM 模型（表 → 类）
├── schemas.py     ← Pydantic（API 进出）
├── cache.py       ← Redis 封装
├── main.py        ← FastAPI 应用（5 个接口）
├── try1.py        ← B2-1 练习
├── crud.py        ← B2-2 练习
├── rel.py         ← B2-3 练习
├── alembic.ini    ← B2-4 配置
└── alembic/       ← B2-4 迁移目录
```

---

## 二、B2-1 · 把表映射成类

### `db.py`

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

URL = "mysql+pymysql://root:__DB_PASSWORD__@127.0.0.1:3306/learn?charset=utf8mb4"

engine = create_engine(URL, echo=False, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
```

**连接串格式**：

```
mysql+pymysql://root:__DB_PASSWORD__@127.0.0.1:3306/learn?charset=utf8mb4
└─────┬──────┘   └┬┘ └──┬──┘ └───┬────┘ └┬┘ └─┬─┘ └──────┬──────┘
   驱动名       用户   密码      主机    端口  库名    字符集
```

**⚠️ `charset=utf8mb4` 必须写**（不写中文乱码，B1 踩过）。

**两个参数**：

| 参数 | 作用 |
|---|---|
| `echo=False` | **`True` 会打印每条 SQL**（调试神器） |
| `pool_pre_ping=True` | 用前 ping 一下，防连接被单方面断开 |

### `models.py`

```python
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(100), unique=True)
    age: Mapped[int | None] = mapped_column(Integer)
    city: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(20))          # B2-4 加的
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())

    articles: Mapped[list["Article"]] = relationship(
        back_populates="author",
        cascade="all, delete-orphan",                              # B2-3 加的
    )


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(100))
    views: Mapped[int | None] = mapped_column(Integer, default=0)

    author: Mapped[User] = relationship(back_populates="articles")
```

### B1 的 SQL ↔ ORM 对照

| SQL | ORM |
|---|---|
| `CREATE TABLE users` | `class User(Base)` + `__tablename__ = "users"` |
| `id INT AUTO_INCREMENT PRIMARY KEY` | `mapped_column(primary_key=True, autoincrement=True)` |
| **`name VARCHAR(50) NOT NULL`** | **`Mapped[str]`**（不是 `str \| None`） |
| **`age INT`（可空）** | **`Mapped[int \| None]`** |
| `email VARCHAR(100) UNIQUE` | `mapped_column(String(100), unique=True)` |
| `DEFAULT CURRENT_TIMESTAMP` | **`server_default=func.now()`**（**必须加括号！**） |
| `FOREIGN KEY (user_id) REFERENCES users(id)` | `mapped_column(ForeignKey("users.id"))` |

### ⚠️ 坑 1：`func.now` 少了括号

```python
server_default=func.now      # ❌
server_default=func.now()    # ✅
```

**报错**：

```
sqlalchemy.exc.ArgumentError: Argument 'arg' is expected to be one of type 'str'
or 'ClauseElement' or 'TextClause',
got '<class 'sqlalchemy.sql.functions._FunctionGenerator'>'
```

**原因**：`func.now`（不调用）是"函数生成器"，不是 SQL 表达式。

**⚠️ 这里的括号规律和 `Depends` / `add_task` 相反**：

| 场景 | 加括号吗 |
|---|---|
| **`Depends(verify_admin)`** | ❌ 不加（以后调） |
| **`bg.add_task(run_task, ...)`** | ❌ 不加（以后调） |
| **`server_default=func.now()`** | ✅ **加**（现在要结果） |
| `select(User)` | ✅ 加（现在要查询对象） |

**判断法**：「是不是要它【以后】调用？」是→不加；不是→加。

### ⚠️ 坑 2：`Mapped[str]` vs `Mapped[str | None]`

```python
name: Mapped[str]           # 对应 NOT NULL
age:  Mapped[int | None]    # 对应允许 NULL
```

**写错不报错，但和数据库结构不一致** —— 以后自动建表会建错。

### `relationship` 的真相（**最容易被误解**）

```python
articles: Mapped[list["Article"]] = relationship(back_populates="author")
author: Mapped[User] = relationship(back_populates="articles")
```

**这两行【不是数据库列】，是虚拟属性。**

**证据（实测）**：

```
users 表真实列: id, name, email, age, city, created_at     ← 没有 articles
User 类属性:   id, name, email, age, city, created_at, articles   ← 多了 articles
```

**数据库里唯一的"连接"是**：`articles.user_id` 存着 `users.id` 的值。

### ⭐ 两个方向的底层 SQL（实测）

```python
a = s.get(Article, 3)
print(a.user_id)     # → 3
u = a.author         # ← 触发查询
```

```sql
SELECT users.id, users.name FROM users WHERE users.id = 3
-- 参数: {'pk_1': 3}
```

```python
u = s.get(User, 3)
arts = u.articles    # ← 触发查询
```

```sql
SELECT articles.id, articles.user_id, articles.title
FROM articles WHERE 3 = articles.user_id
-- 参数: {'param_1': 3}
```

> **`a.author`** = 用 `a.user_id` 查 `users.id`
> **`u.articles`** = 用 `u.id` 查 `articles.user_id`
> **同一个外键，方向不同。**

### ⚠️ 坑 3：去掉 `ForeignKey` 会报错

```python
user_id: Mapped[int] = mapped_column(Integer)      # 没有 ForeignKey
author: Mapped[User] = relationship(back_populates="articles")
```

```
NoForeignKeysError
Could not determine join condition between parent/child tables
on relationship User.articles - there are no foreign keys linking these tables.
```

> **`relationship` 自己不会建立连接，它必须靠 `ForeignKey` 知道"用哪一列连"。**

### 为什么 `"Article"` 带引号

```python
class User(Base):                                    # ← Article 还没定义
    articles: Mapped[list["Article"]] = ...          # 用字符串（前向引用）

class Article(Base):                                 # ← User 已定义
    author: Mapped[User] = ...                       # 不用引号
```

**不加引号 → `NameError: name 'Article' is not defined`**

### `back_populates` 干什么

**让两个方向的内存状态同步。**

**没有它也能查**（因为 `ForeignKey` 还在），**但**：

```python
a = Article(title="新文章")
a.author = tom
tom.articles          # → 不含 a（不同步）❌
```

**名字写错**：`ArgumentError: reverse property 'xxx' does not exist`

---

## 三、B2-2 · ORM 增删改查

### 对照表（B1 的 SQL → ORM）

| 操作 | SQL | ORM |
|---|---|---|
| 查全部 | `SELECT * FROM users` | `s.scalars(select(User)).all()` |
| **按主键查** | `WHERE id=1` | **`s.get(User, 1)`** |
| 条件查 | `WHERE city='北京'` | `.where(User.city == "北京")` |
| 多条件 AND | `WHERE a=1 AND b=2` | `.where(c1, c2)` |
| 多条件 OR | `WHERE a=1 OR b=2` | `.where(or_(c1, c2))` |
| 是空 | `WHERE age IS NULL` | **`.where(User.age.is_(None))`** |
| 不是空 | `WHERE age IS NOT NULL` | `.where(User.age.is_not(None))` |
| 模糊 | `LIKE 'j%'` | `.where(User.name.like("j%"))` |
| 排序 | `ORDER BY age DESC` | `.order_by(User.age.desc())` |
| 分页 | `LIMIT 2 OFFSET 2` | `.limit(2).offset(2)` |
| 计数 | `SELECT COUNT(*)` | `s.scalar(select(func.count()).select_from(User))` |
| **插入** | `INSERT INTO ...` | **`s.add(User(...))` + `s.commit()`** |
| **更新** | `UPDATE ... SET ...` | **改属性 + `s.commit()`** |
| **删除** | `DELETE FROM ...` | **`s.delete(obj)` + `s.commit()`** |

### ⭐ `session` 是"暂存区"

```
你的代码
   ↓  s.add() / 改属性 / s.delete()
【session 暂存区】        ← 还没进数据库
   ↓  s.commit()
【MySQL】                 ← 真的写进去了
```

| 动作 | 数据库变了吗 |
|---|---|
| `s.add(obj)` | ❌ |
| 改 `obj.age = 30` | ❌ |
| **`s.flush()`** | 🟡 **发了 SQL，但没提交**（本 session 能看到） |
| **`s.commit()`** | ✅ |
| `s.rollback()` | ❌ 全部撤销 |

### 实测

```python
with SessionLocal() as s:
    u = User(name="张三", email="zhangsan@example.com", age=24, city="北京")
    s.add(u)
    print(u.id)          # → None（还没提交）
    s.commit()
    print(u.id)          # → 7（有了）
```

### ⭐ `s.get()` 最常用

```python
u = s.get(User, 7)       # SELECT * FROM users WHERE id = 7
```

**优点**：先看 session 缓存，不一定查数据库。

### ⭐ 改数据：直接改属性

```python
u = s.get(User, new_id)
u.age = 30               # ← 没有 UPDATE 语句
s.commit()
```

**生成的 SQL**：

```sql
UPDATE users SET age = 30 WHERE users.id = 7
```

> **`session` 对比"加载时的值"和"现在的值"，只更新变化的列。**
> **这叫 unit of work / 脏数据追踪。**

### `scalars` vs `scalar`

| 方法 | 返回 |
|---|---|
| **`s.scalars(stmt)`** | **多个对象**（可迭代） |
| **`s.scalar(stmt)`** | **一个值**（第一行第一列） |
| `s.execute(stmt)` | 元组行 |
| `.all()` / `.first()` | 列表 / 第一个 |

### ⚠️ 坑

| # | 坑 | 后果 |
|---|---|---|
| **1** | **忘了 `commit`** | **什么都没写进去** |
| 2 | `User.age == None` | ❌ 用 `.is_(None)` |
| 3 | `s.get()` 先看缓存 | 别的连接改了，可能读到旧值（用 `s.expire_all()` / `s.refresh()`） |
| 4 | `expire_on_commit=True`（默认） | commit 后访问属性会重新查库 |

---

## 四、B2-3 · 一对多

### 建关联的两种写法（效果一样）

```python
# ① 从用户这边挂
u.articles.append(Article(title="文章A1", views=10))

# ② 从文章这边指
a.author = u2
```

**实测：两种都会自动填 `user_id`。**

```
提交后 u.articles 有 2 篇: ['文章A1', '文章A2']
每篇的 user_id: [10, 10]        ← 自动填好了
```

**⚠️ 用 ① 之前要 `s.flush()`** —— 否则 `u.id` 还是 `None`，填不了 `user_id`。

### 查关联：`any()`

```python
# 有文章的用户（= B1 题 6）
select(User).where(User.articles.any())

# 没文章的用户（= B1 题 7）
select(User).where(~User.articles.any())      # ~ = NOT
```

**实测**：

```
有文章: ['tom', 'jack', 'bob']
没文章: ['rose', 'lily', 'alice']
```

**比手写 `LEFT JOIN + IS NULL` 直观得多。**

### ⚠️⚠️ 删父级：三个选择

**默认行为：尝试把子记录的 `user_id` 改成 NULL。**

**实测（不加 cascade）**：

```
IntegrityError: (1048, "Column 'user_id' cannot be null")
[SQL: UPDATE articles SET user_id=None WHERE articles.id = 5]
```

| 方案 | 效果 | 怎么写 |
|---|---|---|
| **A. 不做** | **报错，删不掉** | 默认 |
| **B. ORM 级联**（推荐） | **连文章一起删** | **`cascade="all, delete-orphan"`** |
| C. 数据库级联 | 同上（DB 层） | `ON DELETE CASCADE` |

**实测对比**：

```
A（不加 cascade）: 删除失败 ❌ IntegrityError → 用户还在，文章还在
B（加 cascade）:   删除成功 ✅ → 用户没了，文章也没了
```

**`cascade` 常用值**：

| 值 | 意思 |
|---|---|
| `"all"` | 所有操作级联 |
| **`"delete-orphan"`** | **"没人要的就删"**（从列表移除也删） |
| `"save-update"`（默认） | 保存父级时一起保存子级 |
| **`"all, delete-orphan"`** | **最常用组合** |

### ⭐⭐ 关键认知：ORM 的 `ForeignKey` ≠ 数据库的外键约束

**实测 `SHOW CREATE TABLE articles`**：

```sql
CREATE TABLE `articles` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `title` varchar(100) NOT NULL,
  `views` int DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB
```

**⚠️ 没有 `FOREIGN KEY` 约束！**

| 层面 | 有没有 |
|---|---|
| **ORM 层**（`ForeignKey("users.id")`） | ✅ 有 —— **只告诉 SQLAlchemy 怎么 JOIN** |
| **数据库层** | ❌ **没有** |

**后果**：能插 `user_id=9999`（不存在的用户），数据库照收。

**补上真实约束**：

```sql
ALTER TABLE articles
  ADD CONSTRAINT fk_articles_user
  FOREIGN KEY (user_id) REFERENCES users(id)
  ON DELETE CASCADE;
```

---

## 五、B2-4 · Alembic 迁移

### 为什么需要

```sql
DROP TABLE users; CREATE TABLE users (...);    -- ❌ 数据全没、没记录、没法回滚
```

**Alembic 解决**：改模型 → 生成迁移文件（有记录、能回滚、能同步给同事）。

### 初始化（三步）

```bash
cd ~/dev/ai-learning/b2_orm
../.venv/bin/alembic init alembic
```

**`../.venv/bin/alembic`** = 用仓库 venv 里的 alembic（它不在 PATH 里）。

**`init alembic`** 里第二个 `alembic` 是**生成的目录名**（不是程序名）。

### 两处配置

**① `b2_orm/alembic.ini` 第 89 行**：

```ini
sqlalchemy.url = mysql+pymysql://root:__DB_PASSWORD__@127.0.0.1:3306/learn?charset=utf8mb4
```

**② `b2_orm/alembic/env.py`**：

```python
from alembic import context

import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import Base            # ← 加这几行

target_metadata = Base.metadata    # ← 原来是 None
```

**⚠️ `sys.path.insert` 不加会报 `ModuleNotFoundError: No module named 'models'`。**

### ⭐ 基线：`revision -m "baseline"` + `stamp head`

**为什么需要**：**Alembic 只看 `alembic_version` 表里的一个号码，不检查表存不存在。**

```
【没有基线】
alembic_version: (空)  →  upgrade head 从第一个迁移开始执行
                       →  如果里面是 CREATE TABLE users
                       →  ❌ 1050 Table 'users' already exists（实测过）

【有基线】
① revision -m "baseline"   ← 生成空迁移（upgrade/downgrade 都是 pass）
② stamp head               ← 往账本写一笔，不执行任何 SQL
   ↓
alembic_version: d5d7c9db80a8
   ↓
之后的迁移从 d5d7c9db80a8 开始算  →  不会重复建表
```

**实测"表已存在"的报错**：

```
pymysql.err.OperationalError: (1050, "Table 'users' already exists")
```

**⭐ 顺序必须是"先生成 revision，再 stamp"** ——
**反了的话 `stamp head` 没有 head 可盖，只建了空表。**

**判断法**：

```bash
alembic current
# 只有两行 INFO → 账本空的
# d5d7c9db80a8 (head) → ✅ 已盖章
```

### 正常流程

```bash
# ① 改 models.py（加 phone 列）
# ② 生成
../.venv/bin/alembic revision --autogenerate -m "add phone to users"
# ③ ⭐ 打开生成的文件审查
# ④ 执行
../.venv/bin/alembic upgrade head
```

**`--autogenerate` 的实测输出**：

```
INFO [alembic.autogenerate.compare.columns] Detected added column 'users.phone'
```

### ⚠️⚠️⚠️ 事故：`--autogenerate` 会删掉"models 里没有的表"

**我实测删掉过 `big`（10 万行）和 `accounts`。**

**规则**：

```
models 有、数据库没有  →  创建   ✅
两边都有、定义不同      →  修改   ✅
数据库有、models 没有   →  删除   ⚠️⚠️⚠️
```

**生成的代码里有**：

```python
op.drop_table('accounts')      # ⚠️
op.drop_index(op.f('idx_name'), table_name='big')
op.drop_table('big')           # ⚠️
op.add_column('users', sa.Column('phone', sa.String(20), nullable=True))   # ← 只有这个想要
```

**三种避免方法**：

| 方法 | 做法 |
|---|---|
| **① 每次审查，删掉多余行**（最基本） | 手动注释掉 `drop_table` |
| **② `env.py` 里过滤** | 加 `include_object` 函数 |
| ③ 给所有表建模 | 一劳永逸（但临时表不值得） |

### ⚠️ 第二类坑：`upgrade()` 和 `downgrade()` 必须对称

**实测：`downgrade -1` 失败（我删了 upgrade 里的 drop_table，但没删 downgrade 里的 create_table）**

```
alembic downgrade -1
→ ① drop_column('users','phone')  成功（phone 被删了）
→ ② create_table('big')           ❌ 1050 Table 'big' already exists
→ ③ 后面全部中断
```

**结果：数据库和账本不一致**

```
表结构: phone 没了
账本:   还写着 07526c299e4d（以为 phone 在）
```

**修法（两条）**：

```bash
# ① 把账本退到某个已知版本（只改账本）
alembic stamp d5d7c9db80a8

# ② 重新 upgrade
alembic upgrade head
```

**并且要修文件**：

```python
def upgrade() -> None:
    op.add_column('users', sa.Column('phone', sa.String(length=20), nullable=True))

def downgrade() -> None:
    op.drop_column('users', 'phone')          # ← 只有这一行
```

> **规矩：删 `upgrade()` 的一行，就要删 `downgrade()` 里对应的那几行。**

### 第三类坑：约束没有名字

```
UserWarning: Autogenerate rendered a drop_constraint() directive for an
unnamed constraint on table 'articles'; the migration will fail
```

**修法：`models.py` 的 `Base` 里加命名约定**

```python
from sqlalchemy import MetaData

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
```

**⚠️ 要一开始就设好** —— 表建完再加，已有约束名字不会变。

### 常用命令

```bash
alembic revision -m "说明"                  # 空迁移（手写 SQL）
alembic revision --autogenerate -m "说明"   # 自动生成（要审查！）
alembic upgrade head                        # 升到最新
alembic upgrade +1                          # 升一步
alembic downgrade -1                        # 回滚一步
alembic downgrade base                      # 回到空库
alembic current                             # 当前版本
alembic history                             # 历史
alembic stamp head                          # 标记为某版本（不改结构）
alembic stamp <revision>                    # 标记为指定版本
```

### 安全流程

```
① 改 models.py
② alembic revision --autogenerate -m "..."
③ ⭐⭐ 打开 alembic/versions/xxx.py 逐行审查
     · 删掉所有 drop_table（除非真想删）
     · 删掉不属于本次改动的行
     · 检查 __NULL__ 约束名
④ 先在测试库跑
⑤ 确认无误再上生产
⑥ git add alembic/versions/xxx.py  ← 迁移文件要提交！
```

### 迁移文件命名规则（实测）

```
<12位随机hex>_<消息下划线化>.py
```

| `-m` 消息 | 文件名 |
|---|---|
| `"add phone to users"` | `28aefe5932f0_add_phone_to_users.py` |
| `"Add Phone To Users"` | `ea45ce381097_add_phone_to_users.py`（转小写） |
| `"add-phone!"` | `2030ff931546_add_phone.py`（符号变下划线） |
| `"this is a very long message that..."` | `13e4b34f06be_this_is_a_very_long_message_that_should_.py`（截断 40 字符） |

**文件名前缀 = 文件里的 `revision` 值 = `alembic_version` 表里的 `version_num`** ——
**三者必须一致。**

**找最新迁移文件最稳的写法**：

```bash
cat "$(ls -t alembic/versions/*.py | head -1)"
```

---

## 六、B2-5 · Redis 缓存

### 起容器 + 装客户端

```bash
docker run -d --name redis-dev -p 6379:6379 redis:7-alpine
uv add redis
```

**实测版本**：Redis 7.4.12 / redis-py 8.2.0

### 基本操作

```python
import redis

r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True)
#                                            └──────┬──────┘
#                                    必加，否则拿到 b'...' 字节

r.set("greeting", "你好 Redis")
r.get("greeting")                       # → '你好 Redis'
r.delete("greeting")
r.exists("greeting")                    # → 0/1
r.set("tmp", "10秒后过期", ex=10)
r.ttl("tmp")                            # → 10
```

**⚠️ `r.set(key, value)` 存的是【一个】键值对** ——
**值里的空格只是普通字符，不是分隔符。**

**`decode_responses=True` 不加**：

```python
r.get("greeting")    # → b'\xe4\xbd\xa0\xe5\xa5\xbd Redis'
```

### ⭐ Redis 的键：冒号只是普通字符

**`"big:age25:count"` 对 Redis 来说就是一个 15 字符的字符串** ——
**冒号分层是人类约定，Redis 不解析。**

**实测**：

```python
r.set("big:age25:count", 1250)
r.set("bigage25count", 999)
r.keys("*")     # → ['big:age25:count', 'bigage25count']   两个独立键
```

**换成竖线也一样**：

```python
r.set("user|1|name", "tom")
r.keys("user|1|*")    # → ['user|1|city', 'user|1|name']
```

**冒号/竖线的唯一作用**：**人能按前缀筛选**（`r.keys("user:*")` 是通配符匹配）。

**⚠️ 生产别用 `r.keys()`**（会扫全部键，阻塞单线程 Redis）→ 用 `r.scan_iter()`。

**⚠️ `r.keys()` 存整数取出来是字符串**：

```python
r.set("k", 1250)
r.get("k")        # → '1250'  (str!)
```

### ⭐ cache-aside 模式

```python
def query_cached():
    v = r.get(CACHE_KEY)
    if v is not None:
        return int(v), True          # 命中

    v = query_db()
    r.set(CACHE_KEY, v, ex=60)       # 写缓存
    return v, False                  # 回源
```

**实测（10 万行 COUNT，各跑 20 次）**：

| | 耗时 |
|---|---|
| **查 MySQL** | **6.45 ms/次** |
| **读 Redis** | **0.15 ms/次** |
| **快** | **43.1 倍** |

**单次看的实测**：

```
第一次（缓存空）:  42.66ms
之后 5 次（命中）: 0.24 / 0.21 / 0.22 / 0.19 / 0.16 ms
```

> **第一次 42ms 是连接建立 + 缓冲池冷的开销**，正常。

### ⚠️ `if v is not None` 不能用 `if v:`

**实测**：

| 缓存里存的 | `r.get()` | `if v:` | **`if v is not None:`** |
|---|---|---|---|
| `0` | `'0'` | True | True ✅ |
| **`""`（空串）** | `''` | **False ❌ 误判** | **True ✅** |
| 没有 | `None` | False | False ✅ |

### ⭐ 三个经典问题（面试必问）

| 问题 | 触发条件 | 解法 |
|---|---|---|
| **穿透** | **查不存在的数据** | **缓存空值 / 布隆过滤器** |
| **击穿** | **一个热点 key 过期** | 加锁 / 永不过期 / 逻辑过期 |
| **雪崩** | **大量 key 同时过期** | **过期时间加随机** / 多级缓存 / 限流 |

### 防穿透：缓存空值（实测）

```python
NULL = "__NULL__"          # 哨兵


def get_user(uid):
    v = r.get(f"user:{uid}")
    if v is not None:
        return None if v == "NULL" else json.loads(v)

    user = query_db(uid)
    if user is None:
        r.set(f"user:{uid}", "NULL", ex=60)      # ← 缓存"不存在"
        return None
    r.set(f"user:{uid}", json.dumps(user), ex=300)
    return user
```

**实测对比（连查 5 次不存在的 id=999）**：

| 版本 | 查库次数 |
|---|---|
| **不缓存空值** | **5 次**（每次打数据库） |
| **缓存空值** | **1 次**（只有第一次） |

**TTL 实测**：

```
user:1   ttl = 300 秒    ← 真实数据
user:999 ttl = 60 秒     ← 空值哨兵（数据可能马上就有）
```

**为什么要用 `"NULL"` 字符串当哨兵**：

| 值 | 能当哨兵吗 |
|---|---|
| `None` | ❌ **Redis 存不进去**（`r.set(k, None)` 报错） |
| `""` | 🟡 容易和真实空数据混 |
| **`"NULL"` / `"__NULL__"`** | ✅ **明确** |

### 什么时候不该用缓存

| 场景 | 为什么 |
|---|---|
| **强一致性**（余额、库存扣减） | 可能返回旧值 → 算错钱 |
| 数据一直在变 | 刚写就失效 |
| 查询本来就快（走索引） | **加缓存反而多一次网络往返** |
| 一次性数据（报表） | 用完就扔 |

**判断法**：**读/写比 > 10:1 → 值得缓存。**

---

## 七、B2-6 · FastAPI + MySQL + Redis 整合

### 五个文件的分工

| 文件 | 内容 | 只管 |
|---|---|---|
| **`db.py`** | `engine` / `SessionLocal` | 连接 |
| **`models.py`** | ORM 类 | 表结构 |
| **`schemas.py`** | `UserCreate` / `UserOut` | **API 的进出** |
| **`cache.py`** | Redis + JSON | 缓存 |
| **`main.py`** | 5 个接口 | 编排 |

**为什么要 `schemas.py`**：**它是"安全边界"** ——
**ORM 里有但 schema 里没写的字段（比如 `password`），不会被返回。**

### `schemas.py`

```python
class UserOut(BaseModel):
    id: int
    name: str
    email: str | None
    age: int | None
    city: str | None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}   # ⭐ 关键
```

**`from_attributes=True`** —— **允许 Pydantic 读 ORM 对象的属性**（而不是要求 dict）。

**不加**：`ValidationError: Input should be a valid dictionary or instance of UserOut`

### `cache.py`

```python
r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True)
NULL = "__NULL__"


def cache_get(key):
    v = r.get(key)
    if v is None:
        return None, False          # 没缓存
    if v == NULL:
        return None, True           # 缓存了"不存在"
    return json.loads(v), True


def cache_set(key, value, ttl=300):
    if value is None:
        r.set(key, NULL, ex=min(ttl, 60))
    else:
        r.set(key, json.dumps(value, ensure_ascii=False, default=str), ex=ttl)


def cache_del(*keys):
    if keys:
        r.delete(*keys)
```

**`default=str`** —— **`datetime` 不能直接 JSON 序列化，用 `str()` 兜底。**

```
{"created_at": "2026-11-25T06:00:59"}
```

### ⭐ `get_db` 依赖（`yield`）

```python
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

**生命周序**：

```
请求进来 → 建 session → yield 交出 → 接口执行 → return/raise → finally: close
```

**用 `return` 的问题**：**交出去就结束，没有"用完再清理"的机会 → 连接泄漏。**

**`try/finally` 保证**：**即使接口抛 `HTTPException`，也一定 close。**

### 五个接口的缓存策略

| 接口 | 缓存 key | TTL | 写完做什么 |
|---|---|---|---|
| **GET /users/{uid}** | `user:{uid}` | 300s（空值 60s） | —— |
| **GET /users** | `users:all` | 60s | —— |
| **POST /users** | ❌ | —— | **DEL `users:all`** |
| **PUT /users/{uid}** | ❌ | —— | **DEL `user:{uid}` + `users:all`** |
| **DELETE /users/{uid}** | ❌ | —— | **DEL `user:{uid}` + `users:all`** |

### ⭐⭐ 实测：不清缓存会怎样（脏数据）

**我故意做了一个"不清缓存"的版本**：

```
① 先查 id=1：{"city":"北京"}       Redis 缓存: {"city":"北京"}
② PUT 改成 上海：数据库变成 上海
③ 再查：返回 {"city":"北京"}        ← ⚠️ 脏数据！

数据库里实际是什么：
   id  name  city
   1   tom   上海                    ← 数据库是上海，接口返回北京
```

**加了 `cache_del` 之后（实测）**：

```
改之后 Redis 里还有 user:25 吗 → 0（已删除）✅
列表缓存也被清了 → 0 ✅
GET /users/25 → {"city":"成都"} ✅ 新数据
```

**三种缓存更新策略**：

| 策略 | 优点 | 缺点 |
|---|---|---|
| **删除缓存**（推荐） | 简单，不会算错 | 下次读要回源 |
| 更新缓存 | 下次读快 | **并发时容易写乱** |
| 只靠 TTL | 最简单 | 有一段时间脏数据 |

> **⭐ 业界的做法：「先改数据库，再删缓存」。**
> **不要"先删缓存再改库"** —— 并发时可能删完又被旧值填回去。

### ⭐ 完整执行流程（实测日志）

**第一次 `GET /users/1`**：

```
[01] FastAPI 调用 get_db()：建数据库会话
[02] 进入 get_user(uid=1)
[03] 拼缓存 key = 'user:1'
[04] 第 ① 步：查缓存
     🔍 Redis GET 'user:1' → None
        ❌ 缓存没命中（要回源查库）
[05] 第 ② 步：回源查数据库
     🗄️ MySQL: SELECT ... FROM users WHERE ... 参数: {'pk_1': 1}
[06] 数据库查到了 → 转成 dict
[07] 第 ③ 步：写缓存
     💾 Redis SET 'user:1' = {...} (ex=300)
[08] return 给 FastAPI → 按 UserOut 校验 → 转 JSON → 返回浏览器
[09] 接口结束了 → get_db 的 finally 执行：db.close()
```

**第二次 `GET /users/1`**：

```
[29] FastAPI 调用 get_db()：建数据库会话
[30] 进入 get_user(uid=1)
[31] 拼缓存 key = 'user:1'
[32] 第 ① 步：查缓存
     🔍 Redis GET 'user:1' → '{"id": 1, ..., "city": "北京", ...}'
        ✅ 命中！直接返回，不查数据库
[33] 命中真实数据 → 直接返回（全过程没碰数据库）
[34] 接口结束了 → get_db 的 finally 执行：db.close()
```

**`PUT /users/1` 改城市**：

```
[47] FastAPI 调用 get_db()：建数据库会话
[48] 进入 update_user(uid=1)，请求体={...'city': '上海'}
[49] 第 ① 步：查数据库（确认存在）
     🗄️ MySQL: SELECT ...
[50] 第 ② 步：逐个字段赋值
     setattr(u, 'city', '上海')   （原来是 '北京'）        ← 只有这个真变了
[51] 第 ③ 步：commit 写库
     🗄️ MySQL: UPDATE users SET city=%(city)s WHERE users.id = %(users_id)s
            参数: {'city': '上海', 'users_id': 1}
            ⭐ 只 UPDATE 了 city 一列
[52] 第 ④ 步：refresh 重新读一遍
     🗄️ MySQL: SELECT ...
[53] 第 ⑤ 步：⭐ 清缓存
     🗑️ Redis DEL ['user:1', 'users:all']
[54] return
[55] 接口结束了 → get_db 的 finally 执行：db.close()
```

**改完再查 `GET /users/1`**：

```
[59] 第 ① 步：查缓存
     🔍 Redis GET 'user:1' → None
        ❌ 缓存没命中（要回源查库）        ← 因为 [53] 清掉了
[60] 第 ② 步：回源查数据库
[62] 第 ③ 步：写缓存 '{"city": "上海"}' (ex=300)
→ 返回 上海 ✅
```

### 三个"为什么"（从 trace 里看出来的）

| 现象 | 原因 |
|---|---|
| **`[01]` 和 `[09]` 成对出现** | **`get_db` 的 `yield` 把"建 session"和"关 session"拆开了** |
| **`[51]` 的 UPDATE 只有一列** | **SQLAlchemy 对比快照，只发变化的列**（unit of work） |
| **`[59]` 缓存 miss** | **因为 `[53]` 的 DEL**；如果漏了，`[59]` 会命中旧值 |

---

## 八、坑汇总

### B2-1

| # | 坑 | 后果 |
|---|---|---|
| 1 | **`func.now` 少括号** | `ArgumentError: ... got _FunctionGenerator` |
| 2 | `Mapped[str]` / `Mapped[int \| None]` 写反 | 不报错，但和 DB 结构不一致 |
| 3 | **去掉 `ForeignKey`** | `NoForeignKeysError` |
| 4 | 前向引用不加引号 | `NameError: Article is not defined` |
| 5 | `back_populates` 名字写错 | `ArgumentError: reverse property does not exist` |
| 6 | 以为 `articles` 是数据库列 | 去 MySQL 里找，找不到 |

### B2-2

| # | 坑 | 后果 |
|---|---|---|
| 7 | **忘了 `commit`** | 什么都没写 |
| 8 | `== None` | 用 `.is_(None)` |
| 9 | `s.get()` 用缓存 | 可能读到别的连接改之前的旧值 |

### B2-3

| # | 坑 | 后果 |
|---|---|---|
| 10 | **`flush()` 前就用 `u.id`** | 是 `None`，关联失败 |
| 11 | **删父级没 `cascade`** | `IntegrityError: user_id cannot be null` |
| 12 | 以为 `ForeignKey` 建了 DB 约束 | **其实没有** |
| 13 | `cascade="all"` 但列表空 | 还是删不掉（要 `delete-orphan`） |

### B2-4

| # | 坑 | 后果 |
|---|---|---|
| **14** | ⚠️⚠️ **`--autogenerate` 不审查** | **删掉 models 里没定义的表**（我实测删了 `big` + `accounts`） |
| 15 | **`upgrade` 改了但 `downgrade` 没改** | **`downgrade` 失败，DB 和账本不一致** |
| 16 | **`stamp head` 在 `revision` 之前** | **账本空，只建了表** |
| 17 | 约束没名字 | `drop_constraint(None, ...)` 失败 |
| 18 | `env.py` 没加 `sys.path.insert` | `ModuleNotFoundError: No module named 'models'` |
| 19 | 迁移文件没提交 git | 同事拉代码后结构不一致 |

### B2-5

| # | 坑 | 后果 |
|---|---|---|
| 20 | **`if v:` 而不是 `if v is not None:`** | **空字符串被误判"没命中"** |
| 21 | 忘了 `ex=` | 数据永不过期 → 脏数据 + 内存爆 |
| 22 | **Redis 里存 int，取出来是 str** | 要自己 `int()` |
| 23 | `decode_responses=True` 没加 | 拿到 `b'...'` |
| 24 | 生产用 `r.keys()` | 阻塞 Redis（用 `scan_iter`） |
| 25 | 过期时间都一样 | **雪崩** |
| 26 | 缓存了强一致数据 | **算错钱** |

### B2-6

| # | 坑 | 后果 |
|---|---|---|
| **27** | ⚠️⚠️ **写完不清缓存** | **脏数据**（我实测过） |
| 28 | **`UserOut` 忘了 `from_attributes=True`** | `ValidationError` |
| 29 | **`get_db` 用 `return`** | **连接泄漏** |
| 30 | `json.dumps` 忘了 `default=str` | `datetime` 序列化失败 |
| 31 | 列表 TTL 太长 | 新建的用户很久看不到 |
| 32 | `setattr` 循环时 payload 有多余字段 | 静默加到对象上 |

---

## 九、B2 全部文件清单

```
b2_orm/
├── db.py              ← engine + SessionLocal
├── models.py          ← User / Article（含 cascade + phone）
├── schemas.py         ← UserCreate / UserOut
├── cache.py           ← cache_get / cache_set / cache_del
├── main.py            ← 5 个接口
├── try1.py            ← B2-1 练习
├── crud.py            ← B2-2 练习
├── rel.py             ← B2-3 练习
├── alembic.ini        ← B2-4 配置
├── alembic/
│   ├── env.py         ← 已改（target_metadata = Base.metadata）
│   ├── script.py.mako
│   └── versions/
│       ├── d5d7c9db80a8_baseline.py
│       └── 07526c299e4d_add_phone_to_users.py
└── notes.md           ← 本文
```

---

## 十、启动整套服务

```bash
# ① 两个容器
docker start mysql-dev redis-dev
docker ps

# ② 启动 FastAPI
cd ~/dev/ai-learning/b2_orm
../.venv/bin/python -m uvicorn main:app --port 8000 --reload

# ③ 浏览器打开
http://127.0.0.1:8000/docs
```

**测六条**：

```bash
curl "http://127.0.0.1:8000/users/1"
curl "http://127.0.0.1:8000/users/1"

curl "http://127.0.0.1:8000/users/999"

curl -X POST -H "Content-Type: application/json" \
  -d '{"name":"李四","email":"lisi@example.com","age":26,"city":"杭州"}' \
  http://127.0.0.1:8000/users

curl -X PUT -H "Content-Type: application/json" \
  -d '{"name":"李四","email":"lisi@example.com","age":27,"city":"成都"}' \
  http://127.0.0.1:8000/users/<id>

curl -X DELETE http://127.0.0.1:8000/users/<id>
```

**看缓存**：

```bash
docker exec redis-dev redis-cli KEYS "*"
docker exec redis-dev redis-cli TTL "user:1"
```

---

## 十一、还没搞懂的

1. **`expire_on_commit` 到底该 `True` 还是 `False`？** 两种都见过，各自坑在哪？
2. **`sessionmaker` 的 `autocommit` / `autoflush` 是干什么的？**
3. **`include_object` 在 `env.py` 里具体怎么写**，才能只迁移我关心的表？
4. **`alembic check`** 是什么？（听说新版本有）
5. **Redis 的 `hset`（哈希）vs `set` + JSON**，什么时候用哪个更合适？
6. **`scan_iter` 的 `count` 参数**怎么调？
7. **FastAPI 的 `Depends(get_db)` 在 `async def` 接口里能直接用吗**（同步 session 会不会阻塞事件循环）？
8. **`session.get()` 和 `select().where()` 性能差多少**？
9. **缓存和数据库如何保证最终一致**？延迟双删是什么？
10. **Redis 挂了怎么办**？要不要做"缓存降级"（直接查库）？
