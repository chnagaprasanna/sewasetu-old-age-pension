# -*- coding: utf-8 -*-
"""
Nightly deemed-approval job.

Under the Purvanchal Right to Public Services Act, an application not processed
within the statutory SLA stands approved. This job marks such applications
DEEMED_APPROVED and notifies the applicant by SMS.

Scheduled via cron, 02:00 daily. See deploy/crontab.
"""

import os
import sys
import configparser
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import psycopg2
import requests
import logging

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

config = configparser.ConfigParser()
CONFIG_PATH = os.path.join(BASE_DIR, "config", "app.ini")
with open(CONFIG_PATH) as fh:
    config.read_file(fh)

SLA_DAYS = config.getint("pension", "sla_days")
SMS_GATEWAY_URL = config.get("app", "sms_gateway_url")

IST = ZoneInfo("Asia/Kolkata")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

def get_sla_cutoff(now=None):
    """Return the 15-day cutoff as a timezone-naive IST timestamp."""
    if now is None:
        now = datetime.now(IST)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=IST)

    return (now - timedelta(days=SLA_DAYS)).replace(tzinfo=None)


def main(now=None, connection_factory=None):
    if connection_factory is None:
        connection_factory = psycopg2.connect

    conn = connection_factory(
        host=config.get("database", "host"),
        port=config.get("database", "port"),
        dbname=config.get("database", "name"),
        user=config.get("database", "user"),
        password=os.environ.get("SEWA_DB_PASSWORD"),
    )

    cur = None
    try:
        cur = conn.cursor()
        if now is None:
            now = datetime.now(IST)
        elif now.tzinfo is None:
            now = now.replace(tzinfo=IST)

        now = now.astimezone(IST).replace(tzinfo=None)
        cutoff = get_sla_cutoff(now.replace(tzinfo=IST))

        cur.execute(
            """UPDATE applications
               SET status = 'DEEMED_APPROVED',
                   decided_at = %s,
                   decided_by = 'RTPS-AUTO'
               WHERE status = 'PENDING'
                 AND submitted_at <= %s
               RETURNING application_no, mobile""",
            (now, cutoff),
        )
        rows = cur.fetchall()
        conn.commit()

        for app_no, mobile in rows:
            try:
                response = requests.post(
                    SMS_GATEWAY_URL + "/api/send",
                    json={
                        "to": mobile,
                        "text": (
                            "Sewa Setu: your pension application %s stands approved "
                            "under the RTPS Act." % app_no
                        ),
                    },
                    timeout=5,
                )
                response.raise_for_status()
            except requests.RequestException:
                logger.exception(
                    "SMS notification failed for application %s", app_no
                )

        print(
            "%s deemed approval: %d applications approved"
            % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), len(rows))
        )
    finally:
        try:
            if cur is not None:
                cur.close()
        finally:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
