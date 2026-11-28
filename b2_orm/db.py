from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


# mysql+pymysql://用户:密码@主机:端口/库名?charset=utf8mb4
URL = "mysql+pymysql://root:__DB_PASSWORD__@127.0.0.1:3306/learn?charset=utf8mb4"

engine = create_engine(URL,echo=False,pool_pre_ping=True)
Sessionlocal = sessionmaker(bind=engine,expire_on_commit=True)
