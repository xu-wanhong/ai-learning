from sqlalchemy import select
from db import SessionLocal
from models import User, Article

with SessionLocal() as s:
    users = s.scalars(select(User).order_by(User.id)).all()
    for u in users:
        print(u)
    