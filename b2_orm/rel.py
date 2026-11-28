"""b2_orm/rel.py —— B2-3 一对多"""
from sqlalchemy import select

from db import SessionLocal
from models import Article, User


def main():
    # ---------- ① u.articles.append() ----------
    with SessionLocal() as s:
        u = User(name="测试A", email="ta@example.com", city="北京")
        s.add(u)
        s.flush()                          # 拿 id
        u.articles.append(Article(title="文章A1", views=10))
        u.articles.append(Article(title="文章A2", views=20))
        s.commit()
        print(f"u.id={u.id}, 文章={[a.title for a in u.articles]}")
        print(f"自动填的 user_id={[a.user_id for a in u.articles]}")
        uid = u.id

    # ---------- ② a.author = u ----------
    with SessionLocal() as s:
        u2 = User(name="测试B", email="tb@example.com", city="上海")
        s.add(u2)
        s.flush()
        a = Article(title="文章B1", views=5)
        a.author = u2
        s.add(a)
        s.commit()
        print(f"a.user_id={a.user_id}, a.author.name={a.author.name}")

    # ---------- ③ 有文章的用户 ----------
    with SessionLocal() as s:
        print("有文章的:", [u.name for u in s.scalars(select(User).where(User.articles.any()))])

    # ---------- ④ 没文章的用户 ----------
    with SessionLocal() as s:
        print("没文章的:", [u.name for u in s.scalars(select(User).where(~User.articles.any()))])

    # ---------- 清理 ----------
    with SessionLocal() as s:
        u = s.get(User, uid)
        s.delete(u)          # 有 cascade，文章会一起删
        s.commit()
        print("删完测试用户")


if __name__ == "__main__":
    main()