-- ============================================================
-- 阶段 B1 · 综合练习 10 道（含答案）
-- 前提：先跑 setup.sql
-- ============================================================
USE learn;

-- ------------------------------------------------------------
-- 题1 北京用户，按年龄降序              期望 3 行：tom 25 / jack 22 / alice NULL
-- ------------------------------------------------------------
SELECT name, age FROM users WHERE city = '北京' ORDER BY age DESC;

-- ------------------------------------------------------------
-- 题2 年龄 25~30（含），按年龄升序       期望 3 行：tom 25 / lily 28 / rose 30
-- ------------------------------------------------------------
SELECT name, age FROM users WHERE age BETWEEN 25 AND 30 ORDER BY age;

-- ------------------------------------------------------------
-- 题3 名字以 j 开头                     期望 1 行：jack
-- ------------------------------------------------------------
SELECT name FROM users WHERE name LIKE 'j%';

-- ------------------------------------------------------------
-- 题4 没填年龄的                        期望 1 行：alice
-- ------------------------------------------------------------
SELECT name FROM users WHERE age IS NULL;

-- ------------------------------------------------------------
-- 题5 每个城市几个人，多的在前          期望 3 行：北京 3 / 上海 2 / 广州 1
-- ------------------------------------------------------------
SELECT city, COUNT(*) AS 人数
FROM users
GROUP BY city
ORDER BY 人数 DESC;

-- ------------------------------------------------------------
-- 题6 每篇文章 + 作者名                 期望 4 行
-- ------------------------------------------------------------
SELECT a.title, u.name AS 作者
FROM articles a
INNER JOIN users u ON u.id = a.user_id
ORDER BY a.id;

-- ------------------------------------------------------------
-- 题7 没写文章的用户                    期望 3 行：rose / lily / alice
-- ------------------------------------------------------------
SELECT u.name
FROM users u
LEFT JOIN articles a ON u.id = a.user_id
WHERE a.id IS NULL;

-- ------------------------------------------------------------
-- 题8 每人文章数（没写的算 0），多的在前  期望 6 行
--     tom 2 / jack 1 / bob 1 / rose 0 / lily 0 / alice 0
--     ⚠️ 必须用 COUNT(a.id)，不能用 COUNT(*)
-- ------------------------------------------------------------
SELECT u.name, COUNT(a.id) AS 文章数
FROM users u
LEFT JOIN articles a ON u.id = a.user_id
GROUP BY u.id, u.name
ORDER BY 文章数 DESC;

-- ------------------------------------------------------------
-- 题9 浏览量最高的文章                  期望 1 行：Python 并发 200 jack 北京
-- ------------------------------------------------------------
SELECT a.title, a.views, u.name AS 作者, u.city
FROM articles a
INNER JOIN users u ON u.id = a.user_id
ORDER BY a.views DESC
LIMIT 1;

-- ------------------------------------------------------------
-- 题10 分页：按 id 升序，第 2 页，每页 2 条   期望 2 行：3 jack / 4 lily
-- ------------------------------------------------------------
SELECT id, name FROM users ORDER BY id LIMIT 2 OFFSET 2;

-- ============================================================
-- 附加：B1-6 索引实验（10 万行）
-- ============================================================
-- DROP TABLE IF EXISTS big;
-- CREATE TABLE big (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(50), age INT);
-- SET SESSION cte_max_recursion_depth = 200000;
-- INSERT INTO big (name, age)
-- WITH RECURSIVE seq AS (SELECT 1 AS n UNION ALL SELECT n+1 FROM seq WHERE n < 100000)
-- SELECT CONCAT('user', n), n % 80 + 18 FROM seq;
--
-- EXPLAIN SELECT age FROM big WHERE name = 'user50000';   -- type=ALL  rows=100306
-- CREATE INDEX idx_name ON big(name);
-- EXPLAIN SELECT age FROM big WHERE name = 'user50000';   -- type=ref  rows=1
-- EXPLAIN SELECT * FROM big WHERE name LIKE 'user1%';     -- type=range
-- EXPLAIN SELECT * FROM big WHERE name LIKE '%1%';        -- type=ALL

-- ============================================================
-- 附加：B1-7 事务实验
-- ============================================================
-- START TRANSACTION;
-- UPDATE accounts SET balance = balance - 200 WHERE name = 'tom';
-- UPDATE accounts SET balance = balance + 200 WHERE name = 'rose';
-- SELECT name, balance FROM accounts;      -- 800 / 1200
-- ROLLBACK;
-- SELECT name, balance FROM accounts;      -- 1000 / 1000
-- SELECT SUM(balance) FROM accounts;       -- 2000.00
