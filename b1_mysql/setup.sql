-- ============================================================
-- 阶段 B1 · 数据重置脚本（可反复跑）
-- 用法：
--   docker exec -e LANG=C.UTF-8 -i mysql-dev \
--     mysql -uroot -p__DB_PASSWORD__ --default-character-set=utf8mb4 < setup.sql
-- ============================================================

CREATE DATABASE IF NOT EXISTS learn DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
USE learn;

DROP TABLE IF EXISTS articles;
DROP TABLE IF EXISTS users;

-- ---------- 用户表 ----------
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(50) NOT NULL,
    email VARCHAR(100) UNIQUE,
    age INT,
    city VARCHAR(20),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO users (name, email, age, city) VALUES
('tom',   'tom@example.com',   25, '北京'),
('rose',  'rose@example.com',  30, '上海'),
('jack',  'jack@example.com',  22, '北京'),
('lily',  'lily@example.com',  28, '广州'),
('bob',   'bob@example.com',   35, '上海'),
('alice', 'alice@example.com', NULL, '北京');   -- 故意不给 age，用来练 IS NULL

-- ---------- 文章表 ----------
CREATE TABLE articles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    title VARCHAR(100) NOT NULL,
    views INT DEFAULT 0
);

INSERT INTO articles (user_id, title, views) VALUES
(1, 'MySQL 入门',  120),
(1, 'SQL 优化',     80),
(3, 'Python 并发', 200),
(5, 'Linux 排障',  150);

-- ---------- 转账表（练事务用） ----------
DROP TABLE IF EXISTS accounts;
CREATE TABLE accounts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(20) NOT NULL,
    balance DECIMAL(10,2) NOT NULL DEFAULT 0
) ENGINE=InnoDB;

INSERT INTO accounts (name, balance) VALUES
('tom',  1000.00),
('rose', 1000.00);

-- ---------- 验证 ----------
SELECT '=========== 数据准备好了 ===========' AS info;
SELECT id, name, age, city FROM users ORDER BY id;
SELECT id, user_id, title, views FROM articles ORDER BY id;
SELECT id, name, balance FROM accounts ORDER BY id;
