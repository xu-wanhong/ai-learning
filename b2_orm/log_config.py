"""B3-4 · 日志配置：结构化 JSON 日志 + 分级 + 轮转

用 print 的问题：
    ① 没有时间戳（不知道什么时候打的）
    ② 没有等级（分不清是错误还是普通信息）
    ③ 不能关掉（生产环境也照打）
    ④ 不能过滤（几百行里找不到 ERROR）
    ⑤ 不能轮转（日志文件撑爆磁盘）
    ⑥ 格式随便写（机器没法分析）
"""
import json
import logging
import logging.handlers
import os
from datetime import datetime, timezone

LOG_DIR = os.getenv("LOG_DIR", "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


class JsonFormatter(logging.Formatter):
    """把每条日志打成一行 JSON —— 机器能直接解析"""

    # ⚠️ 这些字段绝不能进日志
    SENSITIVE = {"password", "password_hash", "token", "access_token",
                 "authorization", "secret", "api_key"}

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # 把 extra={...} 传进来的字段合并（比如 request_id / path / cost_ms）
        for k, v in record.__dict__.items():
            if k in ("name", "msg", "args", "levelname", "levelno", "pathname",
                     "filename", "module", "exc_info", "exc_text", "stack_info",
                     "lineno", "funcName", "created", "msecs", "relativeCreated",
                     "thread", "threadName", "processName", "process", "taskName",
                     "message"):
                continue
            data[k] = "***" if k.lower() in self.SENSITIVE else v

        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)

        return json.dumps(data, ensure_ascii=False, default=str)


def setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger("app")
    logger.setLevel(LOG_LEVEL)
    logger.handlers.clear()

    fmt = JsonFormatter()

    # ① 输出到文件（按大小轮转：每个 10MB，保留 5 个）
    fh = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # ② 同时输出到终端（开发时看得见）
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger


logger = setup_logging()
