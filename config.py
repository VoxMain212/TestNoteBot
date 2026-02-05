from dotenv import load_dotenv
from os import getenv


load_dotenv()


BOT_TOKEN = getenv("BOT_TOKEN")
DB_PATH = getenv("DB_PATH")