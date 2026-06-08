import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])

DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", 5432))
DB_NAME = os.environ.get("DB_NAME", "jeontrader")
DB_USER = os.environ.get("DB_USER", "jeontrader")
DB_PASSWORD = os.environ["DB_PASSWORD"]

# 발송 규칙
SEND_START_HOUR = 8
SEND_END_HOUR = 24
DAILY_MAX_SEND = int(os.environ.get("DAILY_MAX_SEND", 15))
MIN_INTERVAL_MINUTES = int(os.environ.get("MIN_INTERVAL_MINUTES", 60))
MAX_INTERVAL_MINUTES = int(os.environ.get("MAX_INTERVAL_MINUTES", 180))

# 재고 부족 알림 기준
LOW_STOCK_THRESHOLD = int(os.environ.get("LOW_STOCK_THRESHOLD", 3))
