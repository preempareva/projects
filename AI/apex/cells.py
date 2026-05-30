import logging
import os
from flask import jsonify, session
from hdbcli import dbapi
import datetime
from zoneinfo import ZoneInfo
import calendar
import redis
import json

from dotenv import load_dotenv
load_dotenv()
logger = logging.getLogger("apex.cells")
DEBUG_CELLS_LOGGING = os.getenv("DEBUG_CELLS_LOGGING", "").strip() == "1"

HANA_HOST = os.getenv("HANA_HOST")
HANA_PORT = int(os.getenv("HANA_PORT") or 30015)
HANA_USER = os.getenv("HANA_USER")
HANA_PASSWORD = os.getenv("HANA_PASSWORD")

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT") or 6379)
REDIS_DB = int(os.getenv("REDIS_DB") or 0)

# --- Redis Resilient Setup for KPIs ---
class RedisFallback:
    def __init__(self):
        self.cache = {}
        try:
            import redis
            self.client = redis.StrictRedis(
                host=REDIS_HOST, 
                port=REDIS_PORT, 
                db=REDIS_DB, 
                decode_responses=True, 
                socket_connect_timeout=1
            )
            self.client.ping()
            self.enabled = True
        except Exception:
            self.enabled = False

    def get(self, key):
        if self.enabled:
            try: return self.client.get(key)
            except: pass
        return self.cache.get(key)

redis_client = RedisFallback()

def _connect():
    return dbapi.connect(
        address=HANA_HOST,
        port=HANA_PORT,
        user=HANA_USER,
        password=HANA_PASSWORD
    )

def fetch_cells_data(email=None, external_where=""):
    conn = _connect()
    cur = conn.cursor()

    today = datetime.datetime.now(tz=ZoneInfo("Asia/Kolkata")).date()
    yesterday = today - datetime.timedelta(days=1)
    current_month = today.month
    current_year = today.year
    prev_month_date = today.replace(day=1) - datetime.timedelta(days=1)
    prev_month = prev_month_date.month
    prev_month_year = prev_month_date.year
    current_month_name = calendar.month_abbr[current_month]
    prev_month_name = calendar.month_abbr[prev_month]

    fy_start = datetime.date(today.year, 4, 1) if today.month >= 4 else datetime.date(today.year - 1, 4, 1)
    fy_start_prev = datetime.date(fy_start.year - 1, 4, 1)
    fy_ytd_prev_end = fy_start_prev + (today - fy_start)

    quarter_month = (today.month - 1) // 3 * 3 + 1
    qtd_start = datetime.date(today.year, quarter_month, 1)
    qtd_py_start = datetime.date(today.year - 1, quarter_month, 1)
    try:
        qtd_py_end = today.replace(year=today.year - 1)
    except ValueError:
        qtd_py_end = datetime.date(today.year - 1, 2, 28)

    amount_calc = (
        "CASE WHEN VBTYP IN ('N','O') THEN NETVALUE * -1 ELSE NETVALUE END "
        "* CASE WHEN CURRENCY='USD' THEN KURRF/100 ELSE 1 END"
    )

    today_str = today.strftime("%Y%m%d")
    yesterday_str = yesterday.strftime("%Y%m%d")
    fy_start_str = fy_start.strftime("%Y%m%d")
    fy_start_prev_str = fy_start_prev.strftime("%Y%m%d")
    fy_ytd_prev_end_str = fy_ytd_prev_end.strftime("%Y%m%d")
    qtd_start_str = qtd_start.strftime("%Y%m%d")
    qtd_py_start_str = qtd_py_start.strftime("%Y%m%d")
    qtd_py_end_str = qtd_py_end.strftime("%Y%m%d")

    current_month_start_str = datetime.date(current_year, current_month, 1).strftime("%Y%m%d")
    prev_year_month_start_str = datetime.date(current_year - 1, current_month, 1).strftime("%Y%m%d")
    prev_month_start_str = datetime.date(prev_month_year, prev_month, 1).strftime("%Y%m%d")
    prev_month_last_str = datetime.date(prev_month_year, prev_month, calendar.monthrange(prev_month_year, prev_month)[1]).strftime("%Y%m%d")
    prev_year_prev_month_start_str = datetime.date(prev_month_year - 1, prev_month, 1).strftime("%Y%m%d")
    prev_year_prev_month_end_str = datetime.date(prev_month_year - 1, prev_month, calendar.monthrange(prev_month_year - 1, prev_month)[1]).strftime("%Y%m%d")

    queries = {
        "Today's Sales": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{today_str}'{external_where}",
        "Yesterday's Sales": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{yesterday_str}'{external_where}",
        "YTD": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{fy_start_str}' AND BILLINGDATE<='{today_str}'{external_where}",
        "YTD PY": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{fy_start_prev_str}' AND BILLINGDATE<='{fy_ytd_prev_end_str}'{external_where}",
        "QTD": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{qtd_start_str}' AND BILLINGDATE<='{today_str}'{external_where}",
        "QTD PY": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{qtd_py_start_str}' AND BILLINGDATE<='{qtd_py_end_str}'{external_where}",
        f"{current_month_name} {current_year}": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE BETWEEN '{current_month_start_str}' AND '{today_str}'{external_where}",
        f"{current_month_name} {current_year-1}": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE BETWEEN '{prev_year_month_start_str}' AND '{today_str.replace(str(current_year), str(current_year-1))}'{external_where}",
        f"{prev_month_name} {prev_month_year}": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE BETWEEN '{prev_month_start_str}' AND '{prev_month_last_str}'{external_where}",
        f"{prev_month_name} {prev_month_year-1}": f"SELECT SUM({amount_calc}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE BETWEEN '{prev_year_prev_month_start_str}' AND '{prev_year_prev_month_end_str}'{external_where}",
    }

    results = {}
    for label, sql in queries.items():
        if DEBUG_CELLS_LOGGING:
            print(label, sql)
        try:
            cur.execute(sql)
            val = cur.fetchone()[0]
            if val is not None:
                crore_value = float(val) / 1e7
                if label == "Today's Sales":
                    results[label] = round(crore_value, 2)
                else:
                    results[label] = int(round(crore_value))
            else:
                results[label] = 0
        except Exception as qe:
            logger.error("[KPI query error] %s: %s", label, qe)
            results[label] = 0

    if DEBUG_CELLS_LOGGING:
        print(results)
    try:
        cached_data = redis_client.get(email)
        if cached_data:
            redis_data = json.loads(cached_data)
            designation = redis_data.get("DESIGNATIONNAME", [""])[0].replace(" ", "").replace("/", "").lower()
            if DEBUG_CELLS_LOGGING:
                print(designation)
            if designation != "XXXX":
                for key in ["YTD", "YTD PY"]:
                    results.pop(key, None)
    except Exception as e:
        logger.error("[Error fetching KPI data] %s", e)

    cur.close()
    conn.close()
    return results
