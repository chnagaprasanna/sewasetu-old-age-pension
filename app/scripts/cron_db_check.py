
import configparser
import os
import psycopg2

config = configparser.ConfigParser()
config.read("/app/config/app.ini")

password = os.environ.get("SEWA_DB_PASSWORD")
if not password:
    raise SystemExit("Database password is missing")

conn = psycopg2.connect(
    host=config.get("database", "host"),
    port=config.getint("database", "port"),
    dbname=config.get("database", "name"),
    user=config.get("database", "user"),
    password=password,
    connect_timeout=5,
)

try:
    with conn.cursor() as cur:
        cur.execute("SELECT 1")
        print("Cron database test:", cur.fetchone())
finally:
    conn.close()
