"""SAP blueprint — HANA SQL generation, analytics fast-path, and RAG streaming."""
import calendar
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
_IST = ZoneInfo("Asia/Kolkata")

import numpy as np
import requests
from flask import Blueprint, Response, jsonify, request, session, stream_with_context

import extensions as ext
from services.user_service import get_user_where_clause
from services.formatter import format_rows, normalize_answer
from services.rbac_decorators import admin_required, login_required

logger = logging.getLogger("apex")

sap_bp = Blueprint("sap", __name__)

# ── config ────────────────────────────────────────────────────────────────────
_OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:7b-instruct-q4_K_M")
_OLLAMA_API_URL = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")
_HANA_HOST = os.getenv("HANA_HOST", "")
_HANA_PORT = int(os.getenv("HANA_PORT", "30015"))
_HANA_USER = os.getenv("HANA_USER", "")
_HANA_PASSWORD = os.getenv("HANA_PASSWORD", "")
_REDIS_EXPIRY = int(os.getenv("REDIS_EXPIRY", "86400"))

_SCHEMA = """
sapabap1.ztab_salesv1(
    PLANT, PLANTNAME, STATENAME, BRANDCODE, MATERIALGROUP, MAT_GRP_NAME,
    PARTNERCODE, PARTNERNAME, NETVALUE, BILLINGDATE, COMPANY_CODE
)
"""

_PROMPT_TEMPLATE = """
You are a highly accurate SQL assistant. Generate SQL queries ONLY using the schema provided below.

Rules:
- Use SAP HANA-compatible syntax exclusively.
- Do NOT use MySQL or PostgreSQL syntax.
- Use only columns listed in the schema below. Do NOT reference columns not present in the schema.
- To extract year, use YEAR(billing_date).
- For last N years, use ADD_YEARS(CURRENT_DATE, -N).
- Use LIMIT and OFFSET for pagination.
- Respond with SQL only. Do not include explanations, Markdown formatting, or commentary.

If the user requests a graph, chart, or plot:
- Return an aggregated SQL query.
- Use functions like SUM(), COUNT(), or AVG() on a relevant numeric column.
- Group the data by a time-based column like billing_date or by a category column.

Column selection rules:
- If the user says "show all data" or does not specify any column names -> use SELECT *.
- If the user specifies column names -> only include those columns in the SELECT clause.

Schema: {schema}
User input: "{user_input}"
SQL:
"""

# ── lazy embedder ─────────────────────────────────────────────────────────────
_embedder_cache = None

def _get_embedder():
    global _embedder_cache
    if _embedder_cache is None:
        try:
            from sentence_transformers import SentenceTransformer
            _embedder_cache = SentenceTransformer("all-MiniLM-L6-v2")
        except Exception as exc:
            logger.warning("[SAP] SentenceTransformer not available: %s", exc)
    return _embedder_cache


# ── HANA connection ───────────────────────────────────────────────────────────

def get_hana_connection():
    from hdbcli import dbapi
    return dbapi.connect(
        address=_HANA_HOST,
        port=_HANA_PORT,
        user=_HANA_USER,
        password=_HANA_PASSWORD,
    )


def run_hana_query(query: str):
    conn = None
    try:
        conn = get_hana_connection()
        cur = conn.cursor()
        cur.execute(query)
        if cur.description:
            cols = [c[0] for c in cur.description]
            rows = cur.fetchall()
            cur.close()
            return [dict(zip(cols, row)) for row in rows]
        affected = cur.rowcount
        cur.close()
        return {"affected_rows": affected}
    except Exception as exc:
        return {"error": str(exc)}
    finally:
        if conn:
            conn.close()


# ── helper utilities ──────────────────────────────────────────────────────────

def _hana_amount_expression() -> str:
    return (
        "CASE WHEN VBTYP IN ('N','O') THEN NETVALUE * -1 ELSE NETVALUE END "
        "* CASE WHEN CURRENCY='USD' THEN KURRF/100 ELSE 1 END"
    )


def _hana_shift_months(base_date, month_delta: int):
    month_index = base_date.month - 1 + month_delta
    year = base_date.year + month_index // 12
    month = month_index % 12 + 1
    return datetime(year, month, 1).date()


def _hana_date_window_from_input(user_input: str):
    lower = (user_input or "").lower()
    today = datetime.now(tz=_IST).date()

    if "yesterday" in lower:
        code = (today - timedelta(days=1)).strftime("%Y%m%d")
        return code, code, "yesterday"
    if "today" in lower:
        code = today.strftime("%Y%m%d")
        return code, code, "today"
    if "last month" in lower or "previous month" in lower:
        ms = _hana_shift_months(today, -1)
        me = datetime(ms.year, ms.month, calendar.monthrange(ms.year, ms.month)[1]).date()
        return ms.strftime("%Y%m%d"), me.strftime("%Y%m%d"), "last month"
    m = re.search(r"last\s+(\d+)\s+months?", lower)
    if m:
        n = max(1, min(int(m.group(1)), 12))
        ms = _hana_shift_months(today.replace(day=1), -(n - 1))
        return ms.strftime("%Y%m%d"), today.strftime("%Y%m%d"), f"the last {n} months"
    if "this month" in lower or "current month" in lower:
        ms = today.replace(day=1)
        return ms.strftime("%Y%m%d"), today.strftime("%Y%m%d"), "this month"
    return None, None, "the selected period"


def _hana_extract_limit(user_input: str, default: int = 5, maximum: int = 25) -> int:
    lower = (user_input or "").lower()
    if any(p in lower for p in ["highest one", "top one", "best one", "single best", "top product", "best product"]):
        return 1
    m = re.search(r"\btop\s+(\d+)\b", lower)
    if not m:
        return default
    return max(1, min(int(m.group(1)), maximum))


def _hana_external_where_clause(email: str | None) -> str:
    if session.get("user_type") != "authenticated" or not email:
        return ""
    return get_user_where_clause(email)


def _hana_where_sql(date_start: str | None, date_end: str | None, external_where: str = "") -> str:
    if date_start and date_end:
        return f" WHERE BILLINGDATE BETWEEN '{date_start}' AND '{date_end}'{external_where}"
    if external_where:
        return f" WHERE 1=1{external_where}"
    return ""


def _hana_normalize_rows(result):
    if isinstance(result, dict):
        if result.get("error"):
            return result
        if "affected_rows" in result:
            return []
    return result if isinstance(result, list) else []


def _make_json_safe(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(k): _make_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_make_json_safe(item) for item in value]
    iso = getattr(value, "isoformat", None)
    if callable(iso):
        try:
            return iso()
        except Exception:
            pass
    return str(value)


def _get_hana_context_key() -> str:
    token = session.get("apex_hana_context_token")
    if not token:
        token = uuid.uuid4().hex
        session["apex_hana_context_token"] = token
    return f"apex:last_hana:{token}"


def _store_last_hana_payload(user_input: str, payload: dict) -> None:
    safe = {
        "user_input": user_input,
        "answer": payload.get("answer"),
        "result": _make_json_safe(payload.get("result") or []),
        "sql": payload.get("sql"),
        "title": payload.get("title"),
        "data_source": payload.get("data_source") or "sap_hana",
    }
    try:
        ext.redis_client.set(_get_hana_context_key(), json.dumps(safe), ex=_REDIS_EXPIRY)
    except Exception as exc:
        logger.warning("[SAP] Could not cache HANA context: %s", exc)


def _get_last_hana_payload():
    try:
        raw = ext.redis_client.get(_get_hana_context_key())
        if not raw:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="ignore")
        return json.loads(raw)
    except Exception as exc:
        logger.warning("[SAP] Could not read HANA context: %s", exc)
        return None


# ── analytics payloads ────────────────────────────────────────────────────────

def _hana_summary_payload(email: str | None, external_where: str) -> dict:
    from cells import fetch_cells_data
    cache_key = f"kpi:{email}" if email else None
    summary = None
    if cache_key:
        cached = ext.redis_client.get(cache_key)
        if cached:
            try:
                _c = json.loads(cached)
                # Bypass cache when all KPI values are zero — stale from failed bootstrap
                _has_data = any(isinstance(v, (int, float)) and v != 0 for v in _c.values())
                if _has_data:
                    summary = _c
            except Exception:
                pass
    if not summary:
        summary = fetch_cells_data(email=email, external_where=external_where)
        # If the user filter zeroed everything out (e.g. COMPANY_CODE='XXXX'), retry unfiltered
        if external_where and summary and all(v == 0 for v in summary.values() if isinstance(v, (int, float))):
            logger.info("[KPI] All zeros with external_where, retrying without filter")
            summary = fetch_cells_data(email=email, external_where="")
        if cache_key and summary:
            try:
                ext.redis_client.set(cache_key, json.dumps(summary), ex=_REDIS_EXPIRY)
            except Exception:
                pass
    rows = [{"Metric": label, "Value (Cr)": value} for label, value in summary.items()]
    def _fmt(v):
        try: return f"₹{float(v):,.2f} Cr"
        except: return str(v)
    parts = [f"{k}: {_fmt(summary[k])}" for k in ["Today's Sales", "Yesterday's Sales", "QTD", "YTD"] if k in summary]
    answer = "Sales snapshot — " + " · ".join(parts) if parts else "Sales data is ready."
    return {"sql": "-- KPI summary", "result": rows, "answer": answer, "data_source": "sap_hana", "title": "Sales Summary"}


def _hana_period_sales_payload(user_input: str, external_where: str):
    date_start, date_end, period_label = _hana_date_window_from_input(user_input)
    amount_expr = _hana_amount_expression()
    where_sql = _hana_where_sql(date_start, date_end, external_where)
    sql = (
        f"SELECT ROUND(SUM({amount_expr}) / 10000000, 2) AS REVENUE_CR "
        f"FROM sapabap1.ztab_salesv1{where_sql}"
    )
    result = run_hana_query(sql)
    rows = _hana_normalize_rows(result)
    if isinstance(rows, dict) and rows.get("error"):
        return rows, 500
    revenue = float((rows[0].get("REVENUE_CR", 0) if rows else 0) or 0)
    return {
        "sql": sql,
        "result": [{"PERIOD": period_label.title(), "REVENUE_CR": revenue}],
        "answer": f"{period_label.title()} sales: ₹{revenue:,.2f} Cr",
        "data_source": "sap_hana",
        "title": f"{period_label.title()} Sales",
    }, 200


def _hana_ranked_payload(
    user_input: str,
    external_where: str,
    dimension_label: str,
    dimension_expr: str,
    limit_override: int | None = None,
):
    date_start, date_end, period_label = _hana_date_window_from_input(user_input)
    where_sql = _hana_where_sql(date_start, date_end, external_where)
    limit = limit_override or _hana_extract_limit(user_input)
    amount_expr = _hana_amount_expression()
    sql = (
        f"SELECT TOP {limit} {dimension_expr} AS {dimension_label}, "
        f"ROUND(SUM({amount_expr}) / 10000000, 2) AS REVENUE_CR "
        f"FROM sapabap1.ztab_salesv1{where_sql} "
        f"GROUP BY {dimension_expr} "
        f"ORDER BY SUM({amount_expr}) DESC"
    )
    result = run_hana_query(sql)
    rows = _hana_normalize_rows(result)
    if isinstance(rows, dict) and rows.get("error"):
        return rows, 500
    readable = dimension_label.lower().replace("_", " ")
    if rows:
        top = rows[0]
        top_val = top.get("REVENUE_CR", 0)
        if limit == 1:
            answer = f"The leading {readable} is {top.get(dimension_label)} at {float(top_val):,.2f} crore"
            if date_start:
                answer += f" for {period_label}"
            answer += "."
        else:
            answer = f"Here are the top {limit} {readable} records from SAP HANA"
            if date_start:
                answer += f" for {period_label}"
            answer += "."
    else:
        answer = f"No matching {readable} records were found"
        if date_start:
            answer += f" for {period_label}"
        answer += "."
    return {"sql": sql, "result": rows, "answer": answer, "data_source": "sap_hana",
            "title": dimension_label.replace("_", " ").title()}, 200


def _hana_transaction_detail_payload(user_input: str, external_where: str, limit: int = 100):
    date_start, date_end, period_label = _hana_date_window_from_input(user_input)
    where_sql = _hana_where_sql(date_start, date_end, external_where)
    amount_expr = _hana_amount_expression()
    sql = (
        f"SELECT TOP {limit} BILLINGDATE, PLANTNAME, STATENAME, "
        "CASE WHEN MAT_GRP_NAME IS NULL OR TRIM(MAT_GRP_NAME) = '' "
        "THEN MATERIALGROUP ELSE MAT_GRP_NAME END AS PRODUCT_GROUP, "
        f"PARTNERNAME, ROUND(({amount_expr}) / 10000000, 2) AS REVENUE_CR "
        f"FROM sapabap1.ztab_salesv1{where_sql} "
        f"ORDER BY {amount_expr} DESC"
    )
    result = run_hana_query(sql)
    rows = _hana_normalize_rows(result)
    if isinstance(rows, dict) and rows.get("error"):
        return rows, 500
    period = period_label if date_start else "the requested scope"
    return {
        "sql": sql, "result": rows,
        "answer": f"Showing the detailed SAP HANA table for {period}.",
        "data_source": "sap_hana", "title": "Supporting Transactions",
    }, 200


# ── follow-up & fast-path detection ──────────────────────────────────────────

def _is_follow_up_show_request(user_input: str) -> bool:
    n = re.sub(r"\s+", " ", (user_input or "").strip().lower())
    exact = {"show", "show more", "show all", "show table", "show full table", "show full result",
             "show data", "display table", "display result", "open table"}
    return n in exact or n.startswith("show the table") or n.startswith("show the result")


def _is_follow_up_summary_request(user_input: str) -> bool:
    n = re.sub(r"\s+", " ", (user_input or "").strip().lower())
    markers = ["summary of this", "give summary of this", "summarize this", "summarise this",
               "summary for this table", "summary for this result", "summary for this data",
               "give insight of this", "summarize above", "summary of above",
               "explain this table"]
    return any(m in n for m in markers)


def _is_hana_analytics_query(user_input: str) -> bool:
    lower = (user_input or "").lower()
    direct = ["sales summary", "sales overview", "last month sales", "this month sales",
              "today sales", "yesterday sales", "top products", "top product",
              "best product", "highest product", "product insight", "region performance",
              "compare north", "compare south", "ytd", "qtd"]
    if any(p in lower for p in direct):
        return True
    sales = ["sales", "revenue", "turnover"]
    time_m = ["today", "yesterday", "month", "quarter", "ytd", "qtd", "last", "this", "trend", "summary", "performance"]
    if any(s in lower for s in sales) and any(t in lower for t in time_m):
        return True
    if "product" in lower and any(m in lower for m in ["top", "best", "highest", "leading", "insight"]):
        return True
    if any(m in lower for m in ["region", "state", "zone"]) and any(
        m in lower for m in ["top", "best", "compare", "performance", "north", "south", "east", "west"]
    ):
        return True
    return False


def _build_hana_follow_up_payload(user_input: str):
    last = _get_last_hana_payload()
    if not last:
        return None
    last_input = last.get("user_input") or ""
    email = session.get("user") if session.get("user_type") == "authenticated" else None
    external_where = _hana_external_where_clause(email)
    rows = last.get("result") or []
    lower_last = last_input.lower()

    if _is_follow_up_show_request(user_input):
        if len(rows) > 1:
            refreshed = dict(last)
            refreshed["answer"] = f"Showing the latest SAP HANA result again. Found {len(rows)} row(s)."
            refreshed["data_source"] = "sap_hana"
            return refreshed, 200
        if any(k in lower_last for k in ["product", "products", "material", "materials"]):
            expr = "CASE WHEN MAT_GRP_NAME IS NULL OR TRIM(MAT_GRP_NAME) = '' THEN MATERIALGROUP ELSE MAT_GRP_NAME END"
            return _hana_ranked_payload(last_input, external_where, "PRODUCT_GROUP", expr, limit_override=10)
        if any(k in lower_last for k in ["region", "regions", "state", "states", "zone", "zones",
                                          "north", "south", "east", "west"]):
            expr = "CASE WHEN STATENAME IS NULL OR TRIM(STATENAME) = '' THEN 'Unknown' ELSE STATENAME END"
            return _hana_ranked_payload(last_input, external_where, "REGION", expr, limit_override=10)
        if any(k in lower_last for k in ["sales", "revenue", "turnover", "month", "today", "yesterday"]):
            return _hana_transaction_detail_payload(last_input, external_where)
        refreshed = dict(last)
        refreshed["answer"] = "Showing the latest SAP HANA result again."
        refreshed["data_source"] = "sap_hana"
        return refreshed, 200

    if _is_follow_up_summary_request(user_input):
        summarized = dict(last)
        summarized["answer"] = _summarize_hana_rows(rows, title=last.get("title"))
        summarized["title"] = f"Summary of {last.get('title') or 'Latest Result'}"
        summarized["data_source"] = "sap_hana"
        return summarized, 200

    return None


def _build_hana_fast_path(user_input: str):
    lower = (user_input or "").lower()
    email = session.get("user") if session.get("user_type") == "authenticated" else None
    external_where = _hana_external_where_clause(email)

    if any(k in lower for k in ["sales summary", "sales overview", "summary", "overview", "snapshot", "kpi",
                                  "today sales", "today's sales", "yesterday sales", "yesterday's sales", "ytd", "qtd"]):
        return _hana_summary_payload(email, external_where), 200
    if any(k in lower for k in ["sales", "revenue", "turnover"]) and any(
        k in lower for k in ["last month", "this month", "current month", "today", "yesterday"]
    ):
        return _hana_period_sales_payload(user_input, external_where)
    if any(k in lower for k in ["top", "best"]) and any(k in lower for k in ["product", "products", "material", "materials"]):
        expr = "CASE WHEN MAT_GRP_NAME IS NULL OR TRIM(MAT_GRP_NAME) = '' THEN MATERIALGROUP ELSE MAT_GRP_NAME END"
        return _hana_ranked_payload(user_input, external_where, "PRODUCT_GROUP", expr)
    if "product" in lower and any(k in lower for k in ["highest", "leading", "insight"]):
        expr = "CASE WHEN MAT_GRP_NAME IS NULL OR TRIM(MAT_GRP_NAME) = '' THEN MATERIALGROUP ELSE MAT_GRP_NAME END"
        return _hana_ranked_payload(user_input, external_where, "PRODUCT_GROUP", expr)
    if any(k in lower for k in ["region", "regions", "state", "states", "zone", "zones"]):
        expr = "CASE WHEN STATENAME IS NULL OR TRIM(STATENAME) = '' THEN 'Unknown' ELSE STATENAME END"
        return _hana_ranked_payload(user_input, external_where, "REGION", expr)
    return None


def _summarize_hana_rows(rows, title: str | None = None) -> str:
    rows = format_rows(rows) if isinstance(rows, list) else rows
    if not isinstance(rows, list) or not rows:
        return "There is no previous SAP HANA result available to summarize yet."
    first = rows[0] if isinstance(rows[0], dict) else None
    if not first:
        return f"The latest result contains {len(rows)} row(s)."
    cols = list(first.keys())
    if len(rows) == 1:
        parts = [f"{k}: {v}" for k, v in list(first.items())[:4]]
        return "The latest result contains one row: " + ", ".join(parts) + "."
    def is_num(v):
        try:
            float(v); return True
        except Exception:
            return False
    num_cols = [c for c in cols if any(is_num(r.get(c)) for r in rows)]
    txt_cols = [c for c in cols if c not in num_cols]
    parts = [f"The latest result contains {len(rows)} rows"]
    if num_cols:
        pc = num_cols[0]
        nums = [float(r.get(pc)) for r in rows if is_num(r.get(pc))]
        if nums:
            parts.append(f"{pc} ranges from {min(nums):,.2f} to {max(nums):,.2f}")
            if txt_cols:
                tc = txt_cols[0]
                best = max([r for r in rows if is_num(r.get(pc))], key=lambda r: float(r.get(pc, 0)))
                parts.append(f"the strongest row is {best.get(tc)} at {float(best.get(pc, 0)):,.2f}")
    if title:
        parts.append(f"the table title is {title}")
    return ". ".join(parts) + "."


def _format_hana_payload_for_chat(payload: dict) -> str:
    answer = payload.get("answer") or "SAP HANA results are ready."
    rows = payload.get("result") or []
    if not isinstance(rows, list) or not rows:
        return answer
    lines = ["- " + ", ".join(f"{k}: {v}" for k, v in row.items()) for row in rows[:3]]
    if len(rows) > 3:
        lines.append(f"- Showing {min(len(rows), 3)} of {len(rows)} rows.")
    return answer + "\n\n" + "\n".join(lines)


# ── main HANA query flow ──────────────────────────────────────────────────────

def execute_hana_query_flow(user_input: str):
    if not user_input:
        return {"error": "Missing input"}, 400

    greetings = {"hi", "hello", "hey", "hola", "namaste", "good morning", "good afternoon", "good evening"}
    if user_input.lower() in greetings or any(g in user_input.lower() for g in ["who are you", "what can you do"]):
        return {"answer": "Hello! I can help with SAP HANA data questions, uploaded sales analysis, and general AI chat.", "result": []}, 200

    follow_up = _build_hana_follow_up_payload(user_input)
    if follow_up:
        payload, code = follow_up
        if code < 400:
            _store_last_hana_payload(user_input, payload)
        return payload, code

    fast = _build_hana_fast_path(user_input)
    if fast:
        payload, code = fast
        if code < 400:
            _store_last_hana_payload(user_input, payload)
        return fast

    prompt = _PROMPT_TEMPLATE.format(schema=_SCHEMA, user_input=user_input)
    buffer = ""
    try:
        with requests.post(_OLLAMA_API_URL, json={
            "model": _OLLAMA_MODEL, "prompt": prompt, "temperature": 0.0,
            "top_p": 1, "max_tokens": 200, "stream": True,
        }, stream=True, timeout=60) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    buffer += data.get("response") or data.get("token") or ""
                except Exception:
                    buffer += line

        raw = buffer.strip()
        select_matches = re.findall(r"(?i)(SELECT\s[\s\S]+?;)", raw)
        if select_matches:
            sql_query = select_matches[-1].strip()
        else:
            candidates = re.findall(r"(?i)(SELECT\s[\s\S]+?)(?:;|$)", raw)
            if candidates:
                sql_query = candidates[-1].strip() + ";"
            else:
                return {"error": "[Error] Could not extract SQL.", "detail": raw[:2000]}, 400

        sql_query = re.sub(r"[\r\n]+", " ", sql_query)
        sql_query = re.sub(r"\s+", " ", sql_query).strip()
        if "SELECT" in sql_query.upper() and "TOP" not in sql_query.upper() and "LIMIT" not in sql_query.upper():
            sql_query = sql_query.replace("SELECT", "SELECT TOP 100", 1)

        result = run_hana_query(sql_query)
        if isinstance(result, dict) and result.get("error"):
            err = result["error"]
            # Error 260: column in SELECT not in GROUP BY (Ollama bad SQL). Fall back to summary.
            if isinstance(err, tuple) and len(err) >= 1 and err[0] == 260:
                logger.warning("[SAP] Ollama GROUP BY error, falling back to KPI summary")
                fast_fb = _build_hana_fast_path("sales summary")
                if fast_fb:
                    return fast_fb
            return {"error": err, "sql": sql_query}, 500

        result = _hana_normalize_rows(result)
        if isinstance(result, list):
            result = format_rows(result)
        row_count = len(result) if isinstance(result, list) else 0
        payload = {
            "sql": sql_query, "result": result,
            "answer": f"I've generated and executed the SAP HANA query for you. Found {row_count} matching records.",
            "data_source": "sap_hana",
        }
        _store_last_hana_payload(user_input, payload)
        return payload, 200

    except requests.exceptions.Timeout:
        return {"error": "Request to Ollama timed out (timeout=60s)."}, 504
    except requests.exceptions.ConnectionError:
        if "today" in user_input.lower():
            sql = f"SELECT * FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{datetime.now(tz=_IST).strftime('%Y%m%d')}'"
        elif "top" in user_input.lower() or "best" in user_input.lower():
            sql = "SELECT MATERIALGROUP, SUM(NETVALUE) FROM sapabap1.ztab_salesv1 GROUP BY MATERIALGROUP ORDER BY SUM(NETVALUE) DESC LIMIT 10"
        else:
            return {"error": "Local AI Service (Ollama) is offline.",
                    "suggestion": "Please ensure Ollama is running on port 11434."}, 503
        result = run_hana_query(sql)
        if isinstance(result, dict) and result.get("error"):
            return {"error": result["error"], "sql": sql}, 500
        payload = {"sql": f"-- [OFFLINE MODE] {sql}", "result": result, "data_source": "sap_hana_offline"}
        _store_last_hana_payload(user_input, payload)
        return payload, 200
    except Exception as exc:
        logger.error("[SAP] Query flow error: %s", exc)
        return {"error": f"Query failed: {exc}"}, 500



def _execute_report_from_chat(user_input: str, report_key: str):
    """Run a configured SAP report from a natural-language chat query."""
    from helpers import get_sales_stack
    try:
        sales_stack = get_sales_stack()
        sap = sales_stack.get("sap_api_service")
        llm = sales_stack.get("llm_service")
        if not sap:
            return {"error": "SAP API service is not configured."}, 503

        report = sap.get_report(report_key)
        if not report:
            return {"error": f"SAP report '{report_key}' not found."}, 404

        visible_fields = [f for f in (report.fields or []) if getattr(f, 'field_type', '') != 'hidden']
        field_desc = "\n".join(
            f"  - {f.name} ({f.label}): {getattr(f, 'help_text', '') or ''}, default={getattr(f, 'default', '') or 'empty'}"
            for f in visible_fields
        )
        today = datetime.now(tz=_IST).strftime("%Y%m%d")
        mtd_start = datetime.now(tz=_IST).strftime("%Y%m") + "01"

        params = {}
        if llm and visible_fields:
            prompt = (
                f"Extract SAP report parameters from the user query. "
                f"Respond ONLY with a JSON object mapping parameter names to values. "
                f"Use empty string for parameters not mentioned by the user.\n\n"
                f"Report: {report.label}\n"
                f"Fields:\n{field_desc}\n\n"
                f"Date rules: YYYYMMDD format. Today={today}, this month start={mtd_start}. "
                f"Date range format: [{{date:YYYYMMDD,YYYYMMDD}}]\n\n"
                f"User query: {user_input}\n\nJSON:"
            )
            try:
                params = llm.generate_json(prompt) or {}
            except Exception:
                params = {}

        result = sap.execute_report(report_key, params)
        rows = result.get("rows", [])
        truncated = rows[:500]
        row_notice = (
            f"Showing first {len(truncated):,} of {len(rows):,} rows returned."
            if len(rows) > len(truncated) else None
        )
        return {
            "answer": f"{report.label} — {len(rows)} row(s) returned from SAP.",
            "title": report.label,
            "data": truncated,
            "module": "sap_reports",
            "row_notice": row_notice,
            "next_actions": [
                "Filter by a different date range",
                f"Show top results from {report.label}",
                "Export this to the workspace",
            ],
        }, 200
    except Exception as exc:
        logger.error("[SAP chat] Report execution failed: %s", exc)
        return {"error": f"Report execution failed: {exc}"}, 500

# ── routes ────────────────────────────────────────────────────────────────────

@sap_bp.route("/query", methods=["POST"])
@login_required
def query():
    body = request.get_json() or {}
    user_input = body.get("input", "").strip()
    module = (body.get("module") or body.get("active_module") or "").strip()
    view = body.get("view", "").strip()

    if module == "sap_reports" and view:
        payload, status_code = _execute_report_from_chat(user_input, view)
        return jsonify(payload), status_code

    payload, status_code = execute_hana_query_flow(user_input)
    return jsonify(payload), status_code


@sap_bp.route("/sap/sales-kpis", methods=["GET"])
@login_required
def sales_kpis():
    """Return live SAP HANA KPI figures (MTD, YTD, QTD, today, yesterday) as JSON."""
    from cells import fetch_cells_data
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    try:
        kpis = fetch_cells_data(email=email, external_where=ext_where)
        # If the user filter zeroed everything (e.g. COMPANY_CODE='XXXX'), retry unfiltered
        if ext_where and kpis and all(v == 0 for v in kpis.values() if isinstance(v, (int, float))):
            logger.info("[KPI] All zeros with external_where, retrying without filter")
            kpis = fetch_cells_data(email=email, external_where="")
        return jsonify({"kpis": kpis})
    except Exception as exc:
        logger.warning("[KPI] fetch failed: %s", exc)
        return jsonify({"kpis": {}, "error": str(exc)}), 200


@sap_bp.route("/sap/kpi-debug", methods=["GET"])
@admin_required
def kpi_debug():
    """Diagnostic: shows raw HANA queries, results, external_where, and Redis cache."""
    import datetime
    email = session.get("user")
    user_type = session.get("user_type")

    ext_where = _hana_external_where_clause(email)

    redis_user_raw = ext.redis_client.get(email) if email else None
    redis_kpi_raw  = ext.redis_client.get(f"kpi:{email}") if email else None
    try:
        redis_user = json.loads(redis_user_raw) if redis_user_raw else None
    except Exception:
        redis_user = {"raw": str(redis_user_raw)}
    try:
        redis_kpi = json.loads(redis_kpi_raw) if redis_kpi_raw else None
    except Exception:
        redis_kpi = {"raw": str(redis_kpi_raw)}

    today = datetime.datetime.now(tz=ZoneInfo("Asia/Kolkata")).date()
    yesterday = today - datetime.timedelta(days=1)
    fy_start = datetime.date(today.year, 4, 1) if today.month >= 4 else datetime.date(today.year - 1, 4, 1)
    quarter_month = (today.month - 1) // 3 * 3 + 1
    qtd_start = datetime.date(today.year, quarter_month, 1)
    mtd_start = datetime.date(today.year, today.month, 1)
    amt = (
        "CASE WHEN VBTYP IN ('N','O') THEN NETVALUE * -1 ELSE NETVALUE END "
        "* CASE WHEN CURRENCY='USD' THEN KURRF/100 ELSE 1 END"
    )
    td = today.strftime("%Y%m%d")
    yd = yesterday.strftime("%Y%m%d")
    queries = {
        "Today sum":           f"SELECT SUM({amt}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{td}'{ext_where}",
        "Yesterday sum":       f"SELECT SUM({amt}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{yd}'{ext_where}",
        "MTD sum":             f"SELECT SUM({amt}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{mtd_start.strftime('%Y%m%d')}' AND BILLINGDATE<='{td}'{ext_where}",
        "YTD sum":             f"SELECT SUM({amt}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{fy_start.strftime('%Y%m%d')}' AND BILLINGDATE<='{td}'{ext_where}",
        "QTD sum":             f"SELECT SUM({amt}) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{qtd_start.strftime('%Y%m%d')}' AND BILLINGDATE<='{td}'{ext_where}",
        "Today count (no filter)": f"SELECT COUNT(*) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE='{td}'",
        "MTD count (no filter)":   f"SELECT COUNT(*) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{mtd_start.strftime('%Y%m%d')}'",
        "YTD count (no filter)":   f"SELECT COUNT(*) FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE>='{fy_start.strftime('%Y%m%d')}'",
    }

    raw_results = {}
    hana_error = None
    try:
        conn = get_hana_connection()
        cur = conn.cursor()
        for label, sql in queries.items():
            try:
                cur.execute(sql)
                val = cur.fetchone()[0]
                raw_results[label] = {"value": val, "sql": sql}
            except Exception as qe:
                raw_results[label] = {"error": str(qe), "sql": sql}
        cur.close()
        conn.close()
    except Exception as ce:
        hana_error = str(ce)

    return jsonify({
        "session_email": email,
        "session_user_type": user_type,
        "external_where": ext_where,
        "today": str(today),
        "redis_user_data": redis_user,
        "redis_kpi_cache": redis_kpi,
        "hana_connection_error": hana_error,
        "raw_hana_results": raw_results,
    })


@sap_bp.route("/stream", methods=["POST"])
@login_required
def stream_response():
    data = request.get_json() or {}
    user_input = data.get("input", "").strip()
    if not user_input:
        return Response("data: [Error] No input provided.\n\n", mimetype="text/event-stream")

    user_type = session.get("user_type")
    sse_headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }

    def quick_stream(message: str):
        def _gen():
            yield "data: [Thinking...]\n\n"
            for chunk in message.split("\n"):
                yield f"data: {chunk.replace(chr(10), chr(92) + 'n')}\n\n"
        return Response(stream_with_context(_gen()), headers=sse_headers)

    greetings = {"hi", "hello", "hey", "hola", "namaste", "good morning", "good afternoon", "good evening"}
    if user_input.lower() in greetings:
        return quick_stream(
            "Hello. I can help with General AI chat, SAP HANA business questions, "
            "and Sales Assistant analysis. Try 'Give me a sales summary'."
        )

    if user_type and user_type != "guest":
        follow_up = _build_hana_follow_up_payload(user_input)
        if follow_up:
            h_payload, h_code = follow_up
            if h_code < 400:
                _store_last_hana_payload(user_input, h_payload)
                return quick_stream(_format_hana_payload_for_chat(h_payload))

    if user_type and user_type != "guest" and _is_hana_analytics_query(user_input):
        h_payload, h_code = execute_hana_query_flow(user_input)
        if h_code < 400:
            return quick_stream(_format_hana_payload_for_chat(h_payload))

    context = "No relevant context found."
    if user_type and user_type != "guest":
        try:
            from redis.commands.search.query import Query as RedisQuery
            dept = session.get("designation", "common").lower()
            embedder = _get_embedder()
            if embedder and hasattr(ext.rag_redis_client, "ft"):
                qvec = embedder.encode(user_input, convert_to_numpy=True).astype(np.float32)
                norm = np.linalg.norm(qvec)
                if norm > 0:
                    qvec /= norm
                idx_name = "idx:document_vectors"
                q = (
                    RedisQuery(f"*=>[KNN 3 @embedding $vec AS vector_score]")
                    .sort_by("vector_score")
                    .return_field("text")
                    .return_field("vector_score")
                    .paging(0, 3)
                    .dialect(2)
                )
                results = ext.rag_redis_client.ft(idx_name).search(q, query_params={"vec": qvec.tobytes()})
                chunks = [
                    getattr(doc, "text", "")
                    for doc in results.docs
                    if float(getattr(doc, "vector_score", 1.0)) < 0.7
                ]
                if chunks:
                    context = "\n\n".join(chunks)
        except Exception as exc:
            logger.warning("[SAP] RAG search failed: %s", exc)

    rag_prompt = (
        "You are Apex, a knowledgeable and concise business assistant.\n"
        "If the context below is useful, prioritize it. If not, answer naturally.\n"
        "Do NOT mention file names or say 'from document'. Be direct and professional.\n\n"
        f"Context:\n{context}\n\nQuestion:\n{user_input}\n\nAnswer:\n"
    )

    def event_stream():
        yield "data: [Thinking...]\n\n"
        try:
            with requests.post(_OLLAMA_API_URL, json={
                "model": _OLLAMA_MODEL, "prompt": rag_prompt, "temperature": 0.7, "stream": True,
            }, stream=True, timeout=60) as r:
                r.raise_for_status()
                for line in r.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    try:
                        token = json.loads(line).get("response") or ""
                        if token:
                            yield f"data: {token.replace(chr(10), chr(92) + 'n')}\n\n"
                    except json.JSONDecodeError:
                        continue
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            yield "data: [OFFLINE MODE] Local AI service (Ollama) is offline. Please start Ollama on port 11434.\n\n"
        except Exception as exc:
            yield f"data: [Error] Streaming failed: {exc}\n\n"

    return Response(stream_with_context(event_stream()), headers=sse_headers)


# -- report routes -----------------------------------------------------------


def _report_dates():
    """Return (today_str, mtd_start, prev_start, prev_end) in YYYYMMDD format."""
    today = datetime.now(tz=_IST).date()
    month_start = today.replace(day=1)
    prev_end = month_start - timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    return (
        today.strftime("%Y%m%d"),
        month_start.strftime("%Y%m%d"),
        prev_start.strftime("%Y%m%d"),
        prev_end.strftime("%Y%m%d"),
    )


def _report_fy_start_str() -> str:
    today = datetime.now(tz=_IST).date()
    year = today.year if today.month >= 4 else today.year - 1
    return datetime(year, 4, 1).strftime("%Y%m%d")


@sap_bp.route("/report/sales", methods=["GET"])
@login_required
def report_sales():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, _, _ = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 50 BRANDCODE, MAT_GRP_NAME, "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{mtd_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY BRANDCODE, MAT_GRP_NAME "
        "ORDER BY SUM(" + amt + ") DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Sales by Brand - MTD"})


@sap_bp.route("/report/stock", methods=["GET"])
@login_required
def report_stock():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, _, _ = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 100 MATERIALGROUP, MAT_GRP_NAME, BRANDCODE, "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{mtd_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY MATERIALGROUP, MAT_GRP_NAME, BRANDCODE "
        "ORDER BY SUM(" + amt + ") DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Stock / Product Mix - MTD"})


@sap_bp.route("/report/transit", methods=["GET"])
@login_required
def report_transit():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today = datetime.now(tz=_IST).date()
    seven_ago_s = (today - timedelta(days=7)).strftime("%Y%m%d")
    today_s = today.strftime("%Y%m%d")
    amt = _hana_amount_expression()
    sql = (
        "SELECT BILLINGDATE, PLANTNAME, STATENAME, "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{seven_ago_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY BILLINGDATE, PLANTNAME, STATENAME "
        "ORDER BY BILLINGDATE DESC, REVENUE_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Daily Transit - Last 7 Days"})


@sap_bp.route("/report/vendor-ageing", methods=["GET"])
@login_required
def report_vendor_ageing():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, prev_s, prev_e = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 50 PARTNERCODE, PARTNERNAME, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS MTD_CR, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS PREV_MONTH_CR "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{prev_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PARTNERCODE, PARTNERNAME "
        "ORDER BY MTD_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Vendor Ageing - MTD vs Prior Month"})


@sap_bp.route("/report/branch-ageing", methods=["GET"])
@login_required
def report_branch_ageing():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, prev_s, prev_e = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT PLANTNAME, STATENAME, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS MTD_CR, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS PREV_MONTH_CR "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{prev_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PLANTNAME, STATENAME "
        "ORDER BY MTD_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Branch Ageing - MTD vs Prior Month"})


@sap_bp.route("/report/vendor-backlog", methods=["GET"])
@login_required
def report_vendor_backlog():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, prev_s, prev_e = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 50 PARTNERCODE, PARTNERNAME, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS PREV_MONTH_CR, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS MTD_CR "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{prev_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PARTNERCODE, PARTNERNAME "
        "HAVING SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) "
        "< SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END) "
        "ORDER BY PREV_MONTH_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Vendor Backlog - MTD Below Prior Month"})


@sap_bp.route("/report/vendor-transit", methods=["GET"])
@login_required
def report_vendor_transit():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today = datetime.now(tz=_IST).date()
    seven_ago_s = (today - timedelta(days=7)).strftime("%Y%m%d")
    today_s = today.strftime("%Y%m%d")
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 50 PARTNERCODE, PARTNERNAME, BILLINGDATE, PLANTNAME, "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{seven_ago_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PARTNERCODE, PARTNERNAME, BILLINGDATE, PLANTNAME "
        "ORDER BY BILLINGDATE DESC, REVENUE_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Vendor Transit - Last 7 Days"})


@sap_bp.route("/report/zsales-order", methods=["GET"])
@login_required
def report_zsales_order():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    report_type = request.args.get("type", "brand")
    today_s, mtd_s, _, _ = _report_dates()
    amt = _hana_amount_expression()
    type_map = {
        "state": ("STATENAME", "STATENAME AS DIMENSION"),
        "company": ("COMPANY_CODE", "COMPANY_CODE AS DIMENSION"),
        "brand": ("BRANDCODE", "BRANDCODE AS DIMENSION"),
    }
    group_col, label_col = type_map.get(report_type, type_map["brand"])
    sql = (
        "SELECT TOP 50 " + label_col + ", "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{mtd_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY " + group_col + " "
        "ORDER BY SUM(" + amt + ") DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": f"Z-Sales Order by {report_type.title()} - MTD", "type": report_type})


@sap_bp.route("/report/opportunity-analysis", methods=["GET"])
@login_required
def report_opportunity_analysis():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    fy_start_s = _report_fy_start_str()
    today_s = datetime.now(tz=_IST).strftime("%Y%m%d")
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 30 PARTNERCODE, PARTNERNAME, BRANDCODE, "
        "ROUND(SUM(" + amt + ") / 10000000, 2) AS YTD_REVENUE_CR, COUNT(*) AS LINES "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{fy_start_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PARTNERCODE, PARTNERNAME, BRANDCODE "
        "ORDER BY SUM(" + amt + ") DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Opportunity Analysis - Top Partners YTD"})


@sap_bp.route("/report/opportunity-vs-quotation", methods=["GET"])
@login_required
def report_opportunity_vs_quotation():
    email = session.get("user")
    ext_where = _hana_external_where_clause(email)
    today_s, mtd_s, prev_s, prev_e = _report_dates()
    amt = _hana_amount_expression()
    sql = (
        "SELECT TOP 50 PARTNERCODE, PARTNERNAME, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS THIS_MONTH_CR, "
        "ROUND(SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END) / 10000000, 2) AS LAST_MONTH_CR, "
        "ROUND((SUM(CASE WHEN BILLINGDATE BETWEEN '" + mtd_s + "' AND '" + today_s + "' THEN " + amt + " ELSE 0 END) "
        "- SUM(CASE WHEN BILLINGDATE BETWEEN '" + prev_s + "' AND '" + prev_e + "' THEN " + amt + " ELSE 0 END)) / 10000000, 2) AS DELTA_CR "
        "FROM sapabap1.ztab_salesv1 "
        f"WHERE BILLINGDATE BETWEEN '{prev_s}' AND '{today_s}'" + ext_where + " "
        "GROUP BY PARTNERCODE, PARTNERNAME "
        "ORDER BY THIS_MONTH_CR DESC"
    )
    return jsonify({"result": run_hana_query(sql), "title": "Opportunity vs Quotation - MTD vs Prior Month"})
