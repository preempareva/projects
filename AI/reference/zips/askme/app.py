import os
import re
import glob
import json
import time
import duckdb
import random
import threading
from datetime import datetime, timedelta
import pandas as pd
import requests
import redis
import numpy as np
from dotenv import load_dotenv
from hdbcli import dbapi
from docx import Document
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask import (
    Flask, request, jsonify, render_template, redirect, url_for, session, flash, Response, stream_with_context
)
from cells import fetch_cells_data
from date_filters import get_financial_year_from_input
from sentence_transformers import SentenceTransformer
from redis.commands.search.query import Query
from redis.exceptions import ResponseError

#embedder = SentenceTransformer("all-MiniLM-L6-v2")

embedder = ""

load_dotenv()

# ====================================================================
# 🔥 APP SETUP AND CONFIGURATION
# ====================================================================
app = Flask(__name__)
app.permanent_session_lifetime = timedelta(days=26)
app.config['SESSION_PERMANENT'] = False
app.secret_key = os.getenv("FLASK_SECRET_KEY")

redis_client = redis.StrictRedis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", 6379)),
    db=int(os.getenv("REDIS_DB", 0)),
    decode_responses=True, # Used for all main app/session/KPI logic
)

# This will be used exclusively in the /stream route
rag_redis_client = redis.StrictRedis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", 6379)),
    db=int(os.getenv("REDIS_DB", 0)),
    decode_responses=False,
)

JWT_EXPIRY = int(os.getenv("JWT_EXPIRY"))
REDIS_EXPIRY = int(os.getenv("REDIS_EXPIRY"))

# --- Ollama/LLM Config (Used for both SQL and RAG) ---
OLLAMA_MODEL = "mistral:7b-instruct-q4_K_M"
OLLAMA_API_URL = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")

# --- HANA Config ---
HANA_HOST = os.getenv("HANA_HOST")
HANA_PORT = int(os.getenv("HANA_PORT"))
HANA_USER = os.getenv("HANA_USER")
HANA_PASSWORD = os.getenv("HANA_PASSWORD")

# --- Email Config ---
SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT"))
SMTP_FROM = os.getenv("SMTP_FROM")

# --- SQL Prompt Schema ---
SCHEMA = """
sapabap1.ztab_salesv1(
    PLANT, PLANTNAME, STATENAME, BRANDCODE, MATERIALGROUP, MAT_GRP_NAME,
    PARTNERCODE, PARTNERNAME, NETVALUE, BILLINGDATE, COMPANY_CODE
)
"""

PROMPT_TEMPLATE = """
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
- Group the data by a time-based column like billing_date (using YEAR(), MONTH(), or DATE_TRUNC equivalent) or by a category column like branch or material_group.

Column selection rules:
- If the user says "show all data" or does not specify any column names -> use SELECT *.
- If the user specifies column names -> only include those columns in the SELECT clause.

Schema: {schema}
User input: "{user_input}"
SQL:
"""

PROMPT_TEMPLATE_EXCEL_GENERIC = """
You are a highly accurate SQL assistant. Generate SQL queries ONLY using the columns present in the user's Excel file.

Rules:
- Use standard SQL compatible with DuckDB/SQLite.
- Always use the table name `temp_excel`.
- Only use the columns present in the Excel file.
- Quote column names if they contain spaces or special characters.
- Use LIMIT for pagination. Default to LIMIT 1000 if not specified.
- Respond with SQL only. Do not include explanations or Markdown formatting.
- Do not include any placeholders like [Column Names] or table_name.
- If the user requests a graph, chart, or plot, aggregate using SUM(), COUNT(), or AVG() on numeric columns, and group by a relevant column from the file.

Column selection rules:
- If the user says "show all data" or does not specify any column names -> use SELECT *.
- If the user specifies column names -> only include those columns in the SELECT clause.
- If derived columns are needed (e.g., CASE WHEN ... AS ...), ensure the alias is quoted if it contains spaces.

User input: "{user_input}"
Columns available: {columns}
SQL:
"""


# --- RAG/Vector Search Config ---
INDEX_NAME = "idx:document_vectors"
VECTOR_FIELD_NAME = "embedding"
TEXT_FIELD_NAME = "text"
# ====================================================================
# ⚙️ CORE UTILITY FUNCTIONS
# ====================================================================

def get_hana_connection():
    return dbapi.connect(
        address=HANA_HOST,
        port=HANA_PORT,
        user=HANA_USER,
        password=HANA_PASSWORD,
    )


def send_otp_email(to_email, otp):
    try:
        msg = MIMEMultipart()
        msg["Subject"] = "Your OTP for AskMe Login"
        msg["From"] = SMTP_FROM
        msg["To"] = to_email
        msg.attach(MIMEText(f"Your OTP is: {otp}", "plain"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as smtp:
            smtp.send_message(msg)
    except Exception as e:
        print(f"OTP email failed: {e}")


def run_hana_query(query):
    conn = None
    try:
        conn = get_hana_connection()
        cur = conn.cursor()
        cur.execute(query)
        cols = [c[0] for c in cur.description] if cur.description else []
        rows = cur.fetchall() if cur.description else []
        cur.close()
        return [dict(zip(cols, row)) for row in rows] if rows else {"affected_rows": cur.rowcount}
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()


def get_jwt_token(email):
    key = f"jwt:{email}"
    jwt_token = None

    try:
        jwt_data = redis_client.get(key)
        if jwt_data:
            # redis_client is decode_responses=True, so no decode needed here
            jwt_data = json.loads(jwt_data)
            jwt_token = jwt_data.get("token")
    except Exception as e:
        print(f"[Error] Invalid JWT data in Redis for {email}: {e}")

    if not jwt_token:
        # OTP is generated locally, but the request to MIS API doesn't use it
        otp = str(random.randint(100000, 999999))
        try:
            res = requests.post(
                "https://misapi.rptechindia.com/api/JwtToken/CreateJWTToken",
                headers={"Content-Type": "application/json"},
                json={"email": email, "otp": otp}, # OTP is included but may not be used by the endpoint
                timeout=10
            ).json()

            if res.get("Success") and "Responsedata" in res:
                jwt_token = res["Responsedata"]
                redis_client.set(
                    key,
                    json.dumps({"token": jwt_token, "timestamp": time.time()}),
                    ex=JWT_EXPIRY
                )
                print(f"[Info] New JWT token created and stored for {email}")
            else:
                print(f"[JWT ERROR] {res}")
        except Exception as e:
            print(f"[Error in create_jwt_token] {e}")

    return jwt_token


def get_user_company_data(email, jwt_token=None):
    # This function is long and complex; retaining original logic structure.
    # It reads from a local Excel file and calls external APIs to get user authorization filters.
    try:
        df = pd.read_excel("static/user.xlsx")
        df.columns = [c.strip().lower() for c in df.columns]
        user_row = df[df["email id"].str.lower() == email.lower()]

        allowed_filters = []
        if not user_row.empty:
            user_row = user_row.iloc[0]
            if str(user_row.get("company", "")).strip().upper() == "X":
                allowed_filters.append("COMPANY_CODE")
            if str(user_row.get("branch", "")).strip().upper() == "X":
                allowed_filters.append("PLANT")
            if str(user_row.get("mgr1", "")).strip().upper() == "X":
                allowed_filters.append("MAT_GRP_NAME")
            if str(user_row.get("pgr", "")).strip().upper() == "X":
                allowed_filters.append("BRANDCODE")
            if str(user_row.get("mgr", "")).strip().upper() == "X":
                allowed_filters.append("MATERIALGROUP")
        else:
            allowed_filters = ["COMPANY_CODE", "PLANT", "MAT_GRP_NAME", "BRANDCODE", "MATERIALGROUP"]

        headers = {"Content-Type": "application/json"}
        if jwt_token:
            headers["Authorization"] = f"Bearer {jwt_token}"

        # 1. Get User Info (USERID, DESIGNATIONNAME)
        res = requests.post(
            "https://misapi.rptechindia.com/api/Master/UserInfo",
            headers=headers,
            json={
                "token": "rpt", "userid": "", "id": "", "querytype": "2",
                "search": email, "active": "", "menuid": ""
            },
        ).json()
        if not res.get("Success") or not res.get("Responsedata"):
             # If API call fails, assume no filters and return designation if possible
            return {"DESIGNATIONNAME": ["Default" if not user_row.empty else ""]}

        user_id = res["Responsedata"][0]["USERID"]
        dn = res.get("Responsedata", [{}])[0].get("DESIGNATIONNAME")
        dn = [dn] if isinstance(dn, str) else dn if isinstance(dn, list) else []

        # 2. Get User Filters (Company, Branch, etc.)
        comp_res = requests.post(
            "https://misapi.rptechindia.com/api/TargetAchevement/Company",
            headers=headers,
            json={
                "tokan": "rpt", "querytype": "13", "id1": "1,0", "id2": "",
                "id3": user_id, "search": "", "userid": ""
            },
        ).json()
        if not comp_res.get("Success"):
            return {"COMPANY_CODE": ["XXXX"], "DESIGNATIONNAME": dn} # Fallback filter

        mgr1_map = {
            "P01": "Test and Measurement", "P02": "Fire Safety and Security",
            "P03": "LAN Infrastructure", "P04": "Business Productivity",
            "P05": "Other", "Z01": "COMPONENTS", "Z02": "ENTERPRISE",
            "Z03": "CAREPACK", "Z04": "MOBILE", "Z05": "NETWORKING",
            "Z06": "ONLINE", "Z07": "OTHER", "Z08": "PCD",
            "Z09": "PERIPHERALS", "Z10": "RMA", "Z11": "SOFTWARE",
            "Z12": "EMBEDDED", "Z13": "POWER", "Z14": "MEMORY / STORAGE",
            "Z15": "LIFESTYLE", "Z16": "APPLE", "Z17": "CONSUMER ELECTRONICS",
        }

        column_map = {
            "COMPANY_CODE": "company", "PLANT": "branchcode",
            "MAT_GRP_NAME": "mgr1code", "BRANDCODE": "pgrcode",
            "MATERIALGROUP": "mgrcode",
        }

        result = {}
        for db_col, api_key in column_map.items():
            if db_col not in allowed_filters:
                continue
            values = set()
            for d in comp_res.get("Responsedata", []):
                val = d.get(api_key)
                if not val:
                    continue
                if api_key == "mgr1code":
                    val = mgr1_map.get(val, val)
                values.add(val)
            if values:
                result[db_col] = list(values)
        result.update({"DESIGNATIONNAME": dn})

        return result
    except Exception as e:
        print(f"[Error in get_user_company_data] {e}")
        return {}


def get_user_where_clause(email):
    try:
        cached_data = redis_client.get(email)
        if not cached_data:
            print(f"[Redis Missing] No user data found for {email}, returning blank WHERE")
            return ""

        # redis_client is decode_responses=True
        user_data = json.loads(cached_data)

        conditions = []
        for col, vals in user_data.items():
            if vals:
                if col.upper() == "DESIGNATIONNAME":
                    continue

                # Special skip condition for PLANT 2000
                if col.upper() == "PLANT" and "2000" in vals:
                    continue

                safe_vals = []
                for v in vals:
                    if v is None or str(v).strip() == "":
                        continue
                    # Escape single quotes for HANA SQL
                    safe_vals.append("'" + str(v).replace("'", "''") + "'")

                if safe_vals:
                    conditions.append(f"{col} IN ({', '.join(safe_vals)})")

        if conditions:
            return " AND " + " AND ".join(conditions)
    except Exception as e:
        print(f"[Error] Fetching user data from Redis: {e}")
    return ""


# ====================================================================
# 🌐 FLASK ROUTES
# ====================================================================

@app.route("/")
def index():
    if "user" not in session:
        return redirect(url_for("login"))

    # Guest logic (allowing one visit then clearing)
    if session.get("user_type") == "guest":
        if not session.get("allow_guest"):
            session["allow_guest"] = True
        else:
            session.clear()
            return redirect(url_for("login"))
        email = "_"
        designation = "Guest User"
    else:
        email = session.get("user")
        designation = ""
        try:
            user_data = redis_client.get(email)
            if not user_data:
                # Rebuild data if session exists but cache expired
                jwt_token = get_jwt_token(email)
                user_data = get_user_company_data(email, jwt_token=jwt_token)
                redis_client.set(email, json.dumps(user_data), ex=REDIS_EXPIRY)
            else:
                user_data = json.loads(user_data)

            designation_list = user_data.get("DESIGNATIONNAME", [])
            if designation_list:
                designation = f"({designation_list[0]})"
        except Exception as e:
            print(f"[Error fetching designation] {e}")

    return render_template("index.html", designation=designation, email=email)


@app.route("/special_query", methods=["GET"])
def special_query():
    # Assuming get_special_queries is an imported/defined function, but it's not
    # in the provided script. Mocking empty list for now.
    def get_special_queries(): return []
    results = get_special_queries()
    return jsonify({"cells": results})


@app.route("/save_source", methods=["POST"])
def save_source():
    # Only allow authenticated users
    if session.get("user_type") != "authenticated":
        return jsonify({"error": "Unauthenticated"}), 401

    email = session.get("user")  # email is stored in session["user"] for authenticated users
    if not email:
        return jsonify({"error": "Unauthenticated"}), 401

    data = request.json  # Expecting { "designation": "...", "mode": "..." }

    # Save to Redis with expiry
    redis_client.set(f"src:{email}", json.dumps(data))

    print(f"[Info] Source saved for {email}: {data}")
    return jsonify({"status": "saved"})


@app.route("/get_designations", methods=["GET"])
def get_designations():
    try:
        email = session.get("user")
        if not email:
            return jsonify({"status": "error", "designations": []})

        user_data = redis_client.get(email)
        if not user_data:
            print(f"[Redis Expired] Rebuilding user data for {email}")
            try:
                # Fetch from external source if Redis is missing
                jwt_token = get_jwt_token(email)
                user_data = get_user_company_data(email, jwt_token=jwt_token)
                redis_client.set(email, json.dumps(user_data), ex=REDIS_EXPIRY)
            except Exception as e:
                return jsonify({"status": "error", "message": f"Failed to rebuild user data: {e}"})

        import json
        user_data = json.loads(user_data.decode() if isinstance(user_data, bytes) else user_data)
        designations = user_data.get("DESIGNATIONNAME", [])

        return jsonify({"status": "success", "designations": designations})

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route("/get_kpi")
def get_kpi():
    email = session.get("user")
    if not email or session.get("user_type") != "authenticated":
        return jsonify({})

    data = redis_client.get(f"kpi:{email}")
    if not data:
        print(f"[Redis Expired] Rebuilding KPI cache for {email}")
        try:
            user_data = redis_client.get(email)
            if not user_data:
                # Fallback to rebuild user data if it's missing but we're authenticated
                jwt_token = get_jwt_token(email)
                user_data = get_user_company_data(email, jwt_token=jwt_token)
                redis_client.set(email, json.dumps(user_data), ex=REDIS_EXPIRY)

            external_where = get_user_where_clause(email)
            kpi_data = fetch_cells_data(email, external_where=external_where)
            redis_client.set(f"kpi:{email}", json.dumps(kpi_data), ex=REDIS_EXPIRY)
            data = json.dumps(kpi_data)
        except Exception as e:
            print(f"[Error rebuilding KPI cache] {e}")
            data = json.dumps({})

    return jsonify(json.loads(data))


@app.route("/get_user_details")
def get_user_details():
    email = request.args.get("email")
    if not email:
        return jsonify({"error": "Missing email"}), 400

    data = redis_client.get(email)
    if not data:
        return jsonify({"error": "No data found"}), 404

    try:
        parsed = json.loads(data)
    except json.JSONDecodeError:
        parsed = {"raw": data}

    return jsonify(parsed)


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_type" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        login_type = request.form.get("login_type")
        email = request.form.get("email", "").strip()

        if login_type == "guest":
            session["user"] = "guest"
            session["user_type"] = "guest"
            session.permanent = False
            return redirect(url_for("index"))

        if login_type == "user_otp":
            otp = request.form.get("otp", "").strip()
            stored_otp = session.get("otp")
            otp_time = session.get("otp_time")
            otp_email = session.get("otp_email")

            # --- OTP Validation ---
            if not all([otp, stored_otp, otp_time, otp_email]):
                flash("Missing OTP data. Please try again.", "danger")
                return redirect(url_for("login"))
            if time.time() - otp_time > 300: # 5 minutes expiry
                flash("OTP expired. Please request a new one.", "danger")
                return redirect(url_for("login"))
            if email != otp_email:
                flash("Email mismatch. Please try again.", "danger")
                return redirect(url_for("login"))
            if otp != stored_otp:
                flash("Incorrect OTP. Please try again.", "danger")
                return redirect(url_for("login"))

            # --- Successful Login ---
            session["user"] = email
            session["user_type"] = "authenticated"
            session.permanent = True
            session.pop("otp", None)
            session.pop("otp_time", None)
            session.pop("otp_email", None)

            # --- Fetch and Cache User Data and KPI ---
            jwt_token = get_jwt_token(email)
            user_data = get_user_company_data(email, jwt_token=jwt_token)
            redis_client.set(email, json.dumps(user_data), ex=REDIS_EXPIRY)

            # Store designation for RAG filtering
            if user_data.get("DESIGNATIONNAME"):
                session["designation"] = user_data["DESIGNATIONNAME"][0]

            try:
                kpi_data = fetch_cells_data(email, external_where=get_user_where_clause(email))
                redis_client.set(f"kpi:{email}", json.dumps(kpi_data), ex=REDIS_EXPIRY)
            except Exception as e:
                print(f"[Error fetching KPI data] {e}")
                redis_client.set(f"kpi:{email}", json.dumps({}), ex=REDIS_EXPIRY)

            flash("Login successful!", "success")
            return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/send_otp", methods=["POST"])
def send_otp():
    data = request.get_json()
    email = data.get("email", "").strip()
    if not email:
        return jsonify({"success": False, "message": "Email is required"})

    last_sent = session.get("otp_last_sent")
    if last_sent and (time.time() - last_sent) < 60:
        remaining = int(60 - (time.time() - last_sent))
        return jsonify({"success": False, "message": f"Wait {remaining}s before resending OTP."})

    otp = str(random.randint(100000, 999999))
    print(f"DEBUG OTP: {otp}") # Should be removed in production
    session["otp"] = otp
    session["otp_time"] = time.time()
    session["otp_email"] = email
    session["otp_last_sent"] = time.time()
    # send_otp_email(email, otp) # Disabled for local testing/debug

    return jsonify({"success": True})


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def get_user_mode(email):
    try:
        key = f"src:{email}"
        val = redis_client.get(key)
        if val is None:
            return "general"  # default mode

        # Decode only if it's bytes
        if isinstance(val, bytes):
            val = val.decode("utf-8")

        return val.lower()  # ensure consistent lowercase
    except Exception as e:
        print(f"[Error] Could not fetch mode for {email}: {e}")
        return "general"

@app.route("/get_source_settings")
def get_source_settings():
    user_email = session.get("user")
    if not user_email:
        return {"dashboard": False}

    try:
        return json.loads(redis_client.get(f"src:{user_email}") or "{}")
    except:
        return {"dashboard": False}

# ====================================================================
# 📝 SQL GENERATION ROUTE
# ====================================================================
@app.route("/query", methods=["POST"])
def query():
    email = session.get("user")
    data = request.get_json()
    user_input = data.get("input", "").strip()

    if not user_input:
        return jsonify({"error": "Missing input"}), 400

    # --- 1. Detect Mode and User Filters ---
#    mode = "general"
#    external_where = ""
#    if email and session.get("user_type") == "authenticated":
#        try:
#            cached_data = redis_client.get(email)
#            if not cached_data:
#                jwt_token = get_jwt_token(email)
#                user_data = get_user_company_data(email, jwt_token=jwt_token)
#                redis_client.set(email, json.dumps(user_data), ex=REDIS_EXPIRY)
#            mode_data_raw = get_user_mode(email)
#            # Redis may return bytes, decode if needed
#            if isinstance(mode_data_raw, bytes):
#                mode_data_raw = mode_data_raw.decode("utf-8")
#            mode_data = json.loads(mode_data_raw)
#            mode = mode_data.get("mode", "general") if isinstance(mode_data, dict) else mode_data
#            external_where = get_user_where_clause(email)
#        except Exception as e:
#            print(f"[Error fetching user data: {e}]")
#
#    print(f"Mode detected: {mode}")

    # --- 2. Generate SQL using LLM ---
    print(f"Generating SQL for: {user_input}")
    prompt = PROMPT_TEMPLATE.format(schema=SCHEMA, user_input=user_input)

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "temperature": 0.0,
        "top_p": 1,
        "max_tokens": 200,
        "stream": True,
    }

    buffer = ""
    try:
        # --- Stream LLM Response ---
        with requests.post(OLLAMA_API_URL, json=payload, stream=True, timeout=60) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    data_line = json.loads(line)
                    chunk = data_line.get("response") or data_line.get("token") or ""
                except Exception:
                    chunk = line
                buffer += chunk

        raw = buffer.strip()
        print("📄 [DEBUG] Raw LLM output (first 1000 chars):")
        print(raw[:1000])

        # --- SANITIZE LLM OUTPUT ---
        # Remove any text before first SELECT and after last semicolon
        select_matches = re.findall(r"(?i)(SELECT\s[\s\S]+?;)", raw)
        if select_matches:
            sql_query = select_matches[-1].strip()
        else:
            # fallback: attempt to extract anything that looks like SQL
            sql_candidates = re.findall(r"(?i)(SELECT\s[\s\S]+?)(?:;|$)", raw)
            if sql_candidates:
                sql_query = sql_candidates[-1].strip() + ";"
            else:
                return jsonify({"error": "[Error] Could not extract SQL. LLM output:\n" + raw[:2000]}), 400

        # Remove unwanted line breaks, escape control chars
        sql_query = re.sub(r"[\r\n]+", " ", sql_query)
        sql_query = re.sub(r"\s+", " ", sql_query).strip()

        print("📄 [DEBUG] SQL extracted from LLM:")
        print(sql_query)

        mode = "sap_hana"


        external_where = get_user_where_clause(email)

        # --- 3. Apply SAP HANA filters if needed ---
        if mode == "sap_hana" and external_where:
            external_where = external_where.lstrip("AND ").strip()
            limit_match = re.search(r"\blimit\s+\d+\b", sql_query, re.IGNORECASE)
            limit_clause = limit_match.group(0) if limit_match else ""
            if limit_match:
                sql_query = sql_query[:limit_match.start()].rstrip()
            if re.search(r"\bWHERE\b", sql_query, re.IGNORECASE):
                sql_query = re.sub(r"(?i)\bWHERE\b", f"WHERE {external_where} AND", sql_query, count=1)
            else:
                sql_query = sql_query.rstrip(";") + f" WHERE {external_where}"
            if limit_clause:
                sql_query = sql_query.rstrip(";") + " " + limit_clause

            result = run_hana_query(sql_query)
            return jsonify({"sql": sql_query, "result": result})
            print(sql_query,"dddddddddddddddddddddddddddddddddddddddddddddddddddd")
        # --- SAP HANA MODE ---
        elif mode == "sap_hana":
            print("💻 Executing query in SAP HANA Mode...")
            result = run_hana_query(sql_query)
            return jsonify({"sql": sql_query, "result": result})

        else:
            return jsonify({"error": f"Unknown mode: {mode}"}), 400

    except requests.exceptions.Timeout:
        return jsonify({"error": "Request to Ollama timed out (timeout=60s)."}), 504
    except requests.exceptions.HTTPError as e:
        detail = r.text[:2000] if 'r' in locals() else str(e)
        return jsonify({"error": "Ollama returned HTTP error", "detail": detail}), 500
    except Exception as e:
        print("❌ General Exception:", e)
        return jsonify({"error": f"Query failed: {e}"}), 500

# ====================================================================
# 📚 RAG/VECTOR SEARCH STREAMING ROUTE (DEBUG ENHANCED)
# ====================================================================

@app.route("/stream", methods=["POST"])
def stream_response():
    data = request.get_json()
    user_input = data.get("input", "").strip()
    if not user_input:
        return Response("data: [Error] No input provided.\n\n", mimetype="text/event-stream")

    user_type = session.get("user_type")
    print(f"\n==============================")
    print(f"👤 User type: {user_type}")
    print(f"💬 User input: {user_input}")
    print(f"==============================")

    context = "No relevant context found."

    # ===============================================================
    # 🧠 Step 1: Handle RAG logic only for logged-in users
    # ===============================================================
    if user_type == "guest":
        try:
            # Match internal docs by department
            dept = session.get("designation", "common").lower()
            filter_tag = "*"
            key_prefix = f"doc:internal:{dept}:"
            print(f"🏷️ Department: {dept}")
            print(f"🔎 Redis key prefix: {key_prefix}")

            # --- Embed user query (ensure correct vector dimension) ---
            query_vec = embedder.encode(user_input, convert_to_numpy=True)
            print(f"🧮 Query vector type: {type(query_vec)}, shape: {getattr(query_vec, 'shape', 'N/A')}")

            query_norm = np.linalg.norm(query_vec)
            if query_norm > 0:
                query_vec /= query_norm
            query_vector_bytes = query_vec.astype(np.float32).tobytes()
            print(f"📏 Encoded query vector length (bytes): {len(query_vector_bytes)}")

            # --- RediSearch vector query ---
            k = 3
            print(f"🔍 Running vector search on Redis index '{INDEX_NAME}' with top-k = {k}...")
            q = (
                Query(f"{filter_tag}=>[KNN {k} @{VECTOR_FIELD_NAME} $vec AS vector_score]")
                .sort_by("vector_score")
                .return_field(TEXT_FIELD_NAME)
                .return_field("vector_score")
                .paging(0, k)
                .dialect(2)
            )

            results = rag_redis_client.ft(INDEX_NAME).search(q, query_params={"vec": query_vector_bytes})
            print(f"✅ Redis returned {len(results.docs)} docs")

            # --- Extract top chunks ---
            top_chunks = []
            for idx, doc in enumerate(results.docs):
                try:
                    score = float(doc.vector_score)
                except Exception:
                    score = 1.0
                print(f"   📄 Doc {idx+1}: score={score}")

                if score < 0.7:
                    # Access text safely from the Redis Document
                    text_value = getattr(doc, TEXT_FIELD_NAME, None)
                    if text_value is None:
                        text_value = doc.__dict__.get(TEXT_FIELD_NAME, "")
                    if isinstance(text_value, bytes):
                        text_value = text_value.decode("utf-8", errors="ignore")
                    print(f"      ✔️ Accepted chunk (len={len(text_value)} chars, score={score:.3f})")
                    top_chunks.append(text_value)
                else:
                    print(f"      ❌ Rejected (score={score:.3f} too high)")

            if top_chunks:
                context = "\n\n".join(top_chunks)
                print(f"🧩 Final context assembled with {len(top_chunks)} chunks ({len(context)} chars total)")
            else:
                print("⚠️ No relevant chunks selected (all scores too high).")

        except Exception as e:
            print(f"[Error] ❌ RediSearch query failed: {e}")
            context = "Search unavailable or no relevant documents found."

    else:
        print("👤 Guest user — skipping Redis RAG search.")

    # ===============================================================
    # 🪶 Step 2: Build prompt for Mistral (always used for answering)
    # ===============================================================
    rag_prompt = f"""
You are a knowledgeable and concise assistant.
Use only the information from the following context to answer accurately.
Do NOT mention file names, folder names, or say "from document".
Keep the tone natural and professional.

Context:
{context}

Question:
{user_input}

Answer:
"""
    print(rag_prompt)
    print(f"🧾 Prompt prepared (length={len(rag_prompt)} chars)")
    print(f"🚀 Sending request to Mistral model '{OLLAMA_MODEL}'")
    # ===============================================================
    # 🔄 Step 3: Stream Mistral response
    # ===============================================================
    def event_stream():
        payload = {
            "model": OLLAMA_MODEL,
            "prompt": rag_prompt,
            "temperature": 0.7,
            "top_p": 1,
            "stream": True,
        }

        try:
            with requests.post(OLLAMA_API_URL, json=payload, stream=True) as r:
                r.raise_for_status()
                buffer = b""

                for chunk in r.iter_content(chunk_size=2048):
                    buffer += chunk
                    try:
                        lines = buffer.decode("utf-8").splitlines()
                        buffer = b""
                    except UnicodeDecodeError:
                        continue

                    for line in lines:
                        try:
                            data_line = json.loads(line)
                            token = data_line.get("response") or data_line.get("token") or ""
                            if token:
                                yield f"data: {token}\n\n"
                        except json.JSONDecodeError:
                            continue

        except Exception as e:
            print(f"[Error] ❌ Streaming failed: {str(e)}")
            yield f"data: [Error] Streaming failed: {str(e)}\n\n"

    return Response(stream_with_context(event_stream()), mimetype="text/event-stream")


def warm_up_mistral():
    while True:
        try:
            requests.post(
                OLLAMA_API_URL,
                json={"model": OLLAMA_MODEL, "prompt": "Ping", "stream": False},
                timeout=10
            )
        except Exception:
            pass
        time.sleep(180)


if __name__ == "__main__":
    # Start the LLM warm-up thread
    threading.Thread(target=warm_up_mistral, daemon=True).start()

    # Run the Flask app
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
