import os
from contextvars import ContextVar
import mysql.connector
from dotenv import load_dotenv

load_dotenv()
DEMO_MODE = ContextVar("ntrip_demo_mode", default=False)
DEMO_DB = "n_trip_demo"


def in_demo_mode():
    return DEMO_MODE.get()


def get_db_connection():
    actual = os.getenv("DB_NAME", "n_trip")
    if actual.casefold() == DEMO_DB.casefold():
        raise RuntimeError("DB_NAME must identify the real schema, not the demo schema.")
    return mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=DEMO_DB if in_demo_mode() else actual,
    )
