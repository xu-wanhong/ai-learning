from datetime import datetime
from sqlalchemy import DateTime,ForeignKey,String,Integer,func
from sqlalchemy.orm import Mapped,mapped_column,DeclarativeBase,relationship

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True,autoincrement=True)
    name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(100),unique=True)
    age: Mapped[int | None] = mapped_column(Integer)
    city: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str | None] = mapped_column(String(100))   # B3-2 加的
    created_at: Mapped[datetime | None] = mapped_column(DateTime,server_default=func.now())

    articles: Mapped[list["Article"]] = relationship(back_populates="author", cascade="all, delete-orphan")

    def __repr__(self)-> str:
        return f"<user id={self.id} name={self.name!r} city={self.city}>"


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(100))
    views: Mapped[int | None] = mapped_column(Integer, default=0)

    author: Mapped[User] = relationship(back_populates="articles")

    def __repr__(self) -> str:
        return f"<Article id={self.id} title={self.title!r} views={self.views}>"
        