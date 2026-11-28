"""b2_orm/crud.py —— B2-2 增删改查"""
from sqlalchemy import func, select

from db import SessionLocal
from models import User


def main():
    # ---------- ① 增 ----------
    with SessionLocal() as s:
        u = User(name="张三", email="zhangsan@example.com", age=24, city="北京")
        s.add(u)
        print(f"commit 前 id={u.id}")
        s.commit()
        print(f"commit 后 id={u.id}")
        new_id = u.id

    # ---------- ② 查（主键）----------
    with SessionLocal() as s:
        print(s.get(User, new_id))

    # ---------- ③ 查（条件）----------
    with SessionLocal() as s:
        users = s.scalars(select(User).where(User.city == "北京")).all()
        print([u.name for u in users])

    # ---------- ④ 查（多条件 + 排序）----------
    with SessionLocal() as s:
        users = s.scalars(
            select(User)
            .where(User.city == "北京", User.age.is_not(None))
            .order_by(User.age.desc())
        ).all()
        print([(u.name, u.age) for u in users])

    # ---------- ⑤ 改 ----------
    with SessionLocal() as s:
        u = s.get(User, new_id)
        print(f"改前 age={u.age}")
        u.age = 30
        s.commit()
        print(f"改后 age={u.age}")

    # ---------- ⑥ 删 ----------
    with SessionLocal() as s:
        s.delete(s.get(User, new_id))
        s.commit()
        print(f"删完 get={s.get(User, new_id)}")

    # ---------- ⑦ 计数 ----------
    with SessionLocal() as s:
        print(f"总数={s.scalar(select(func.count()).select_from(User))}")


if __name__ == "__main__":
    main()