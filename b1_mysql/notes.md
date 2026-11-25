# 阶段 B1 · MySQL 数据库基础

2026-11-24 · macOS · MySQL 8.4.13（Docker）

> **阶段 A 的数据都存在内存里（`TASKS = {}`），服务一重启就没了。**
> **B1 学的就是「怎么把数据存下来」。**

---

## 一、环境：Docker 起 MySQL

### 启动容器（第一次）

```bash
docker run -d --name mysql-dev \
  -e MYSQL_ROOT_PASSWORD=__DB_PASSWORD__ \
  -e LANG=C.UTF-8 \
  -p 3306:3306 \
  mysql:8.4 \
  --character-set-server=utf8mb4 \
  --collation-server=utf8mb4_0900_ai_ci \
  --skip-character-set-client-handshake
```

| 参数 | 作用 |
|---|---|
| `-d` | 后台跑 |
| `--name mysql-dev` | 容器名 |
| `-e MYSQL_ROOT_PASSWORD=__DB_PASSWORD__` | 设 root 密码 |
| **`-e LANG=C.UTF-8`** | **容器里的语言环境（不加 → 中文打不出来）** |
| `-p 3306:3306` | 端口映射 |
| `--character-set-server=utf8mb4` | 服务器字符集 |
| `--skip-character-set-client-handshake` | **忽略客户端的字符集声明，强制 utf8mb4** |

### 登录（**日常用这个**）

```bash
docker exec -e LANG=C.UTF-8 -it mysql-dev mysql -uroot -p__DB_PASSWORD__ --default-character-set=utf8mb4
```

**建议做成别名**：

```bash
echo "alias my='docker exec -e LANG=C.UTF-8 -it mysql-dev mysql -uroot -p__DB_PASSWORD__ --default-character-set=utf8mb4'" >> ~/.zshrc
source ~/.zshrc
```

以后只敲 `my`。

### 日常命令

```bash
docker start mysql-dev        # 启动（重启电脑后要跑）
docker stop mysql-dev         # 停止
docker ps | grep mysql-dev    # 看状态
```

---

## 二、⚠️ 两个中文坑（**都踩过**）

### 坑 1：中文打出来是空白

**原因**：**容器里 `LANG=` 空，`LC_CTYPE="POSIX"`** —— POSIX 不认识多字节字符，`readline` 直接丢弃中文。

**实测**：

```
不加 -e LANG=C.UTF-8 → LC_CTYPE="POSIX"     中文打出来是空白
加了                  → LC_CTYPE="C.UTF-8"   正常
```

**修法**：`docker exec -e LANG=C.UTF-8 ...`

### 坑 2：中文存成 13 字节乱码

**原因**：**连接字符集是 `latin1`（不是 utf8mb4）**。

**实测对比**（插 `北京`）：

```
latin1 存的：  åŒ—äº¬   HEX=C3A5C592E28094C3A4C2BAC2AC   13 字节   ❌
utf8mb4 存的： 北京      HEX=E58C97E4BAAC                  6 字节    ✅
```

**⚠️ 最坑的地方**：**在 latin1 连接里 `SELECT` 也显示"北京"** ——
因为存坏了、读的时候又反着坏回来，**看起来正常**。
**但换个连接读就是乱码，`WHERE city='北京'` 也查不到（实测匹配 0 行）。**

**修法**：`--default-character-set=utf8mb4`

### 验证

```sql
SHOW VARIABLES LIKE 'character_set_client';    -- 必须 utf8mb4
SELECT HEX(city), LENGTH(city) FROM users;     -- 北京应为 E58C97E4BAAC / 6
```

---

## 三、三层结构

```
MySQL 服务器
  └── 数据库（database）     learn
        └── 表（table）      users / articles
              └── 行（row）  tom / rose / jack
```

```sql
CREATE DATABASE learn;
USE learn;
```

---

## 四、建表

```sql
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(50) NOT NULL,
    email VARCHAR(100) UNIQUE,
    age INT,
    city VARCHAR(20),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### 逐列解释

| 列 | 类型 | 约束 | 意思 |
|---|---|---|---|
| **`id`** | `INT` | **`AUTO_INCREMENT` + `PRIMARY KEY`** | **自增主键**（不用给，自动 1,2,3…） |
| `name` | `VARCHAR(50)` | **`NOT NULL`** | 最多 50 字符，不能空 |
| `email` | `VARCHAR(100)` | **`UNIQUE`** | 不能重复（但可以为 NULL） |
| `age` | `INT` | —— | 可以空，**可以是负数**（业务规则靠应用层管） |
| `created_at` | `DATETIME` | **`DEFAULT CURRENT_TIMESTAMP`** | 不给就填当前时间 |

### 约束的实测效果

```
不给 name         → ERROR 1364: Field 'name' doesn't have a default value
重复 email        → ERROR 1062: Duplicate entry 'tom@example.com'
name 超过 50 字    → ERROR 1406: Data too long for column 'name'
```

### 三种"唯一"的区别

| | 不能重复 | 不能为 NULL | 一张表几个 |
|---|---|---|---|
| **`PRIMARY KEY`** | ✅ | ✅ | **只能 1 个** |
| **`UNIQUE`** | ✅ | ❌（可以为 NULL） | **可以很多个** |

### 常用数据类型

| 类型 | 存什么 | 注意 |
|---|---|---|
| `INT` | 整数 | 范围约 ±21 亿 |
| `BIGINT` | 大整数 | 用户 ID 可能很大 |
| **`VARCHAR(N)`** | 变长字符串 | N = 最大字符数 |
| `TEXT` | 长文本 | 不用指定长度 |
| `DATETIME` | 日期时间 | |
| **`DECIMAL(10,2)`** | **精确小数** | **钱必须用这个，不能用 `FLOAT`** |

> **为什么钱不能用 `FLOAT`**：浮点有精度误差。金额一律 `DECIMAL(10,2)`。

### `AUTO_INCREMENT` 的坑

**失败/删除的 ID 不会回收。**

```
id  name
1   tom
3   rose      ← 2 被一次失败的插入消耗掉了
```

**id 不连续是正常的，不要试图修复。**

### 改表（不想删表重建）

```sql
ALTER TABLE users ADD COLUMN phone VARCHAR(20);          -- 加列
ALTER TABLE users MODIFY COLUMN name VARCHAR(100);       -- 改类型
ALTER TABLE users DROP COLUMN phone;                     -- 删列
RENAME TABLE users TO members;                           -- 改表名
```

---

## 五、⭐ 大小写规则（**上线才炸的坑**）

| 对象 | 区分大小写？ | 实测 |
|---|---|---|
| **SQL 关键字**（`SELECT`） | ❌ **不区分** | `select 1` = `SeLeCt 1` |
| **表名** | ⚠️ **Linux 上区分** | `MixedCase` ≠ `mixedcase` |
| **列名** | ❌ 不区分 | `ID` = `id` |
| **字符串的值** | ✅ **区分** | `'Tom'` ≠ `'tom'` |

**实测（你的 Docker 容器）**：

```
lower_case_table_names = 0          ← Linux 默认，区分
SELECT * FROM MixedCase;  → ✅
SELECT * FROM mixedcase;  → ❌ ERROR 1146: Table doesn't exist
```

**⚠️ 为什么危险**：**macOS/Windows 上通常不区分，本地跑得好，上线到 Linux 就 1146。**

**规矩**：**表名一律小写 + 下划线**（`users`、`user_orders`），**关键字大写**。

---

## 六、CRUD 四件套

```sql
-- 增
INSERT INTO users (name, email, age, city) VALUES
('tom', 'tom@example.com', 25, '北京'),
('rose', 'rose@example.com', 30, '上海');

-- 查
SELECT * FROM users;
SELECT id, name, age FROM users;

-- 改
UPDATE users SET age = 26 WHERE name = 'tom';

-- 删
DELETE FROM users WHERE name = 'jack';
```

### ⚠️⚠️ 最危险的规矩

> **`UPDATE` / `DELETE` 不带 `WHERE` = 全表操作。**

```sql
UPDATE users SET age = 0;      -- ❌ 所有人年龄变 0
DELETE FROM users;             -- ❌ 全删
```

**MySQL 不会问你"确定吗"。**

**安全习惯**：

1. **先 `SELECT` 看一眼要动哪些行**
2. **或者用 `LIMIT` 兜底**：`DELETE FROM users WHERE age < 20 LIMIT 1;`
3. **重要数据先备份**：`CREATE TABLE users_backup AS SELECT * FROM users;`

### 常见报错

| 现象 | 原因 |
|---|---|
| `ERROR 1062 Duplicate entry` | 插了重复的 `UNIQUE` 值 |
| `ERROR 1054 Unknown column 'tom'` | **字符串没加引号** → MySQL 当成了列名 |
| `Query OK, 0 rows affected` | **`WHERE` 没匹配到任何行 —— 不报错！** 名字可能拼错了 |

> **`0 rows affected` 要警觉** —— 这可能是 `WHERE` 写错了。

### 三个"清空"命令

| 命令 | 表还在 | 数据 | 自增 | 能回滚 |
|---|---|---|---|---|
| `DELETE FROM t;` | ✅ | 全删 | 不重置 | ✅ |
| `TRUNCATE TABLE t;` | ✅ | 全删 | **重置** | ❌ |
| **`DROP TABLE t;`** | ❌ **表没了** | 全没 | —— | ❌ |

### `IF EXISTS` / `IF NOT EXISTS`

```sql
DROP TABLE IF EXISTS accounts;                  -- 不存在也不报错
CREATE TABLE IF NOT EXISTS accounts (...);      -- 已存在也不报错
```

**实测**：

```
DROP TABLE demo_t;              → ERROR 1051: Unknown table
DROP TABLE IF EXISTS demo_t;    → ✅ 通过（留一个 Note）
```

**用途**：让建表脚本可以反复跑。

---

## 七、`WHERE` 的所有条件

| 需求 | 写法 |
|---|---|
| 等于 | `WHERE city = '北京'` |
| 不等于 | `WHERE city != '北京'` 或 `<>` |
| 范围 | `WHERE age BETWEEN 25 AND 30`（闭区间） |
| 在列表里 | `WHERE city IN ('北京','上海')` |
| 不在列表 | `WHERE city NOT IN (...)` |
| **包含** | `WHERE name LIKE '%关%'` |
| **开头** | `WHERE name LIKE '张%'` |
| **一个字符** | `WHERE name LIKE '_o%'` |
| **是空** | **`WHERE age IS NULL`** |
| **不是空** | **`WHERE age IS NOT NULL`** |
| 多个条件 | `WHERE a=1 AND b=2` |

### `LIKE` 两个通配符

| 符号 | 意思 | 实测（数据 tom/rose/jack/lily/bob/alice） |
|---|---|---|
| **`%`** | 任意多个字符（含 0 个） | `'_o%'` → tom, rose, bob |
| **`_`** | **正好一个字符** | `'_o_'` → tom, bob（rose 4 个字符，❌） |

### ⚠️ NULL 的坑（最隐蔽）

```sql
WHERE age = NULL        -- ❌ 永远 0 行
WHERE age != NULL       -- ❌ 永远 0 行
WHERE age IS NULL       -- ✅ 1 行
```

**为什么**：`NULL` = "未知"。**"未知等于未知吗" → MySQL 回答"我不知道"** → 不满足 `WHERE`。

**`NULL` 参与任何运算还是 `NULL`**：

```
age   age+1    age>20
25    26       true
NULL  NULL     NULL     ← 加 1 还是空
```

### ⚠️ `AND` 优先级高于 `OR`

```sql
WHERE age=25 OR age=30 AND id=3         → MySQL 算成 age=25 OR (age=30 AND id=3)   实测 2 行
WHERE (age=25 OR age=30) AND id=3       → 实测 1 行
```

> **规矩：同时用 `AND` 和 `OR` 一律加括号。**

---

## 八、`ORDER BY` / `LIMIT` / `OFFSET`

```sql
SELECT name, age FROM users ORDER BY age DESC;              -- 降序
SELECT name, age FROM users ORDER BY city ASC, age DESC;    -- 多列
SELECT name FROM users ORDER BY id LIMIT 2 OFFSET 2;        -- 分页
```

### ⭐ 连回 Day 39

```python
# Day 39 手算的（FastAPI 分页）
"skip": (page - 1) * size,   →  SQL 的 OFFSET
"limit": size,                →  SQL 的 LIMIT
```

```sql
-- 第 2 页，每页 2 条
LIMIT 2 OFFSET 2
```

### `NULL` 排序位置

**MySQL 把 `NULL` 当"最小的值"**：

- **`ASC`** → `NULL` 排最前
- **`DESC`** → `NULL` 排最后

### ⚠️ 分页必须带 `ORDER BY`

```sql
SELECT * FROM users LIMIT 10;          -- ❌ 顺序不确定，翻页会重复/漏数据
SELECT * FROM users ORDER BY id LIMIT 10;   -- ✅
```

---

## 九、⭐ 联表（`JOIN`）

### 外键

```sql
CREATE TABLE articles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,       -- ← 存的是 users.id
    title VARCHAR(100) NOT NULL,
    views INT DEFAULT 0
);
```

**`articles.user_id` 存 `users.id` 的值** —— 表示"这篇文章是哪个用户写的"。

### `INNER JOIN` vs `LEFT JOIN`（**核心**）

**数据**：

```
users:    1 tom, 2 rose, 3 jack, 4 lily, 5 bob, 6 alice
articles: (1,tom)×2, (3,jack)×1, (5,bob)×1
```

| JOIN 类型 | 结果行数 | 内容 |
|---|---|---|
| **`INNER JOIN`** | **4** | **只有有文章的（rose/lily/alice 消失）** |
| **`LEFT JOIN`** | **7** | **所有人都在，没文章的填 `NULL`** |

> **为什么 `LEFT JOIN` 是 7 行不是 6 行**：**tom 有两篇文章，出现 2 行。6 用户 + tom 多 1 行 = 7。**

### 语法

```sql
SELECT u.name, a.title
FROM users u
INNER JOIN articles a ON u.id = a.user_id;
```

```sql
SELECT u.name, a.title
FROM users u
LEFT JOIN articles a ON u.id = a.user_id;
```

### ⭐ 经典套路：找出"没有关联"的

```sql
SELECT u.id, u.name
FROM users u
LEFT JOIN articles a ON u.id = a.user_id
WHERE a.id IS NULL;
```

**实测**：`rose / lily / alice`

**用途**：找出没下过单的用户、没被引用的文件、没回复的消息。

### ⚠️ 条件放 `ON` 还是 `WHERE`（**结果完全不同**）

```sql
-- ❌ 会退化成 INNER（把 NULL 行过滤掉了）
FROM users u LEFT JOIN articles a ON u.id = a.user_id WHERE a.views > 100

-- ✅ 保留没文章的人
FROM users u LEFT JOIN articles a ON u.id = a.user_id AND a.views > 100
```

---

## 十、`GROUP BY` / `HAVING` / `COUNT`

```sql
SELECT city, COUNT(*) AS 人数
FROM users
GROUP BY city
ORDER BY 人数 DESC;
```

**实测**：`北京 3 / 上海 2 / 广州 1`

### `COUNT(*)` vs `COUNT(列)`

```sql
SELECT COUNT(*), COUNT(age), COUNT(city) FROM users;
```
```
6      5      6
       ↑ alice 的 age 是 NULL，不数
```

| 写法 | 数什么 |
|---|---|
| **`COUNT(*)`** | **行数**（含 NULL） |
| **`COUNT(列)`** | **这列不是 NULL 的行数** |

### ⭐⭐ 最重要的规矩

> **`LEFT JOIN` 之后统计右表数量，必须用 `COUNT(右表的列)`，不能用 `COUNT(*)`。**

**实测对比（每人文章数）**：

| 写法 | rose 那组 |
|---|---|
| **`COUNT(a.id)`** | **0** ✅ |
| `COUNT(*)` | **1** ❌ |

### `GROUP BY` 的硬规矩

```sql
SELECT city, name, COUNT(*) FROM users GROUP BY city;
```
```
ERROR 1055: ... 'learn.users.name' which is not functionally dependent on
columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by
```

**`SELECT` 的每一列必须是：① 在 `GROUP BY` 里 ② 或被聚合函数包住。**

**调试用**：`GROUP_CONCAT(name)` 把组内所有值拼起来看

```
city  人数 这组有谁
北京  3    tom,jack,alice
```

### `WHERE` vs `HAVING`

| | `WHERE` | `HAVING` |
|---|---|---|
| 执行时机 | **分组之前** | **分组之后** |
| 筛什么 | **行** | **组** |
| 能用聚合函数 | ❌ | ✅ |

```sql
... WHERE age IS NOT NULL GROUP BY city              -- 先踢掉 alice 再分组
... GROUP BY city HAVING COUNT(*) >= 2               -- 只留人数 ≥ 2 的组
```

### 完整执行顺序（**记住就不会乱**）

```sql
SELECT   ⑤
FROM     ①
JOIN     ②
WHERE    ③
GROUP BY ④
HAVING   ⑥
ORDER BY ⑦
LIMIT    ⑧
```

> **`SELECT` 在 `WHERE` 之后执行** —— 所以 `WHERE` 里不能用 `SELECT` 的别名，但 `ORDER BY` 可以。

---

## 十一、⭐ 索引 + `EXPLAIN`

### 实测（10 万行，`WHERE name = 'user50000'`，跑 200 次）

| | 200 次总耗时 | 每次 |
|---|---|---|
| **无索引** | **3.532s** | **17.7ms** |
| **有索引** | **0.102s** | **0.51ms** |
| **提升** | **≈ 35 倍** | |

### `EXPLAIN` 看这 4 列

```sql
EXPLAIN SELECT age FROM big WHERE name = 'user50000';
```

**无索引**：

```
type=ALL      key=NULL       rows=100306    Extra=Using where
```

**有索引**：

```
type=ref      key=idx_name   rows=1         Extra=NULL
```

| 列 | 好的值 | 坏的值 |
|---|---|---|
| **`type`** | **`const` / `ref` / `range`** | **`ALL`（全表扫）** |
| `key` | 有索引名 | `NULL` |
| **`rows`** | **越小越好** | **10 万、100 万** |
| `Extra` | `NULL` / `Using index` | `Using where` / `Using filesort` / `Using temporary` |

### `type` 从好到坏

```
system > const > eq_ref > ref > range > index > ALL
                                              ↑ 最差
```

### 主键天然有索引

```sql
EXPLAIN SELECT * FROM big WHERE id = 50000;
```
```
type=const    key=PRIMARY    rows=1
```

### 索引的操作

```sql
CREATE INDEX idx_name ON big(name);      -- 建
DROP INDEX idx_name ON big;              -- 删
SHOW INDEX FROM big;                     -- 看有哪些
```

### 索引的代价（**不是免费的**）

| | 有索引 | 无索引 |
|---|---|---|
| 读（SELECT） | ✅ 快 35 倍 | ❌ 慢 |
| **写（INSERT/UPDATE/DELETE）** | ❌ **慢**（要维护索引） | ✅ 快 |
| 占硬盘 | ❌ 占 | ✅ 不占 |

**所以"给每列都加索引"是错的。**

### 什么时候该加

| 情况 | 加吗 |
|---|---|
| 常出现在 `WHERE` 的列 | ✅ |
| 常用来 `JOIN` 的列（`user_id`） | ✅ |
| 常 `ORDER BY` 的列 | ✅ 考虑 |
| **区分度低的列**（性别只有 2 个值） | ❌ |
| 表很小（几百行） | ❌ |

### ⚠️ 索引失效的四个坑

| # | 坑 | 修法 |
|---|---|---|
| **1** | **`LIKE '%x%'`** | 改成前缀匹配 `'x%'` |
| **2** | **`WHERE DATE(created_at) = '...'`** | **列上套了函数** → 改范围查询 |
| 3 | `WHERE age + 1 = 26` | 改 `WHERE age = 25` |
| 4 | 给区分度低的列建索引 | 别建 |

**坑 1 实测**：

```
WHERE name LIKE 'user1%'  → type=range   ✅ 走索引
WHERE name LIKE '%1%'     → type=ALL     ❌ 全表扫
```

**坑 2 的正确写法**：

```sql
-- ❌ 索引失效
WHERE DATE(created_at) = '2026-11-24'

-- ✅ 索引生效
WHERE created_at >= '2026-11-24 00:00:00'
  AND created_at <  '2026-11-25 00:00:00'
```

### 组合索引的"最左前缀"

```sql
CREATE INDEX idx_city_age ON users(city, age);
```

| 查询 | 用得上吗 |
|---|---|
| `WHERE city = '北京'` | ✅ |
| `WHERE city='北京' AND age>25` | ✅ |
| **`WHERE age > 25`** | ❌ **跳过了第一列，用不上** |

---

## 十二、事务

### 三条命令

| 命令 | 作用 |
|---|---|
| **`START TRANSACTION;`** | 开始事务（从这里攒着） |
| **`COMMIT;`** | 确认 —— 真正生效 |
| **`ROLLBACK;`** | 反悔 —— 全部撤销 |

### 实测：`ROLLBACK`（钱回来了）

```sql
START TRANSACTION;
UPDATE accounts SET balance = balance - 200 WHERE name = 'tom';
UPDATE accounts SET balance = balance + 200 WHERE name = 'rose';
SELECT name, balance FROM accounts;      -- tom 800 / rose 1200
ROLLBACK;
SELECT name, balance FROM accounts;      -- tom 1000 / rose 1000  ← 回来了
```

### 实测：`COMMIT`（钱真少了）

```sql
START TRANSACTION;
UPDATE accounts SET balance = balance - 200 WHERE name = 'tom';
UPDATE accounts SET balance = balance + 200 WHERE name = 'rose';
COMMIT;
SELECT SUM(balance) FROM accounts;       -- 2000.00  ← 总额守恒
```

### `ACID`（面试会问）

| 字母 | 意思 | 大白话 |
|---|---|---|
| **A**tomicity 原子性 | 要么全做，要么全不做 | 不能只扣不加 |
| **C**onsistency 一致性 | 数据始终合法 | 总额永远 2000 |
| **I**solation 隔离性 | 并发事务互不干扰 | 同时转账不会算错 |
| **D**urability 持久性 | `COMMIT` 之后丢不了 | 断电也不丢 |

### `autocommit` —— 为什么平时不用写 `COMMIT`

```sql
SHOW VARIABLES LIKE 'autocommit';    -- ON
```

**`ON` = 每条 SQL 自动提交。`START TRANSACTION` 的作用是"暂时关掉自动提交，攒着"。**

### 踩的坑

| # | 坑 | 说明 |
|---|---|---|
| **1** | 没开事务就 `ROLLBACK` | **没用** —— `autocommit=1` 已经提交了 |
| **2** | **`DROP` / `ALTER` / `TRUNCATE` 不能回滚** | 它们会"隐式提交" |
| **3** | 事务开太久 | **锁表**，别人改不了那行 |
| **4** | `COMMIT` 前忘了 `WHERE` | **事务救不了你** |
| 5 | 连接断开 | 未提交的事务**自动回滚**（但别依赖这个） |

### 钱必须用 `DECIMAL`

```sql
balance DECIMAL(10,2) NOT NULL DEFAULT 0
```

**`FLOAT` 有精度误差**，存钱会出错。

### 加锁读（进阶）

```sql
START TRANSACTION;
SELECT balance FROM accounts WHERE name = 'tom' FOR UPDATE;   -- 锁住这行
UPDATE accounts SET balance = balance - 200 WHERE name = 'tom';
COMMIT;
```

**`FOR UPDATE`** = 读的时候锁住，别人改不了。**做库存扣减/抢红包必须用。**

---

## 十三、Python 侧（B2 会用到）

```python
# 真实项目里的写法
try:
    db.begin()                       # START TRANSACTION
    db.execute("UPDATE ... ")
    db.execute("UPDATE ... ")
    db.commit()                      # COMMIT
except Exception:
    db.rollback()                    # ROLLBACK
    raise
```

**或者用上下文管理器**：

```python
with db.transaction():               # 自动 commit / rollback
    ...
```

**这就是 B2（SQLAlchemy）要学的。**

---

## 十四、完整数据重置脚本

见同目录的 `setup.sql`。

---

## 十五、练习答案

见同目录的 `queries.sql`（10 道题 + 每题的标准答案和行数）。

---

## 十六、还没搞懂的

1. `EXPLAIN ANALYZE` 和 `EXPLAIN` 有什么区别？（听说会真的执行）
2. 组合索引 `(city, age)` 里，如果查 `WHERE city='北京' ORDER BY age`，索引能同时加速排序吗？
3. 事务隔离级别有四种（读未提交/读已提交/可重复读/串行化），默认是哪个？什么时候要改？
4. 死锁是怎么产生的？MySQL 怎么处理？
5. 主从复制 / 读写分离是干什么的？
6. 一张表最多建多少个索引比较合理？
7. `VARCHAR(50)` 和 `VARCHAR(255)` 在性能上有区别吗？
