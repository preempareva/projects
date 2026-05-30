# Apex Project - AWS Deployment & Run Guide

This guide provides instructions for DevOps/Cloud Engineers to deploy and run the **Apex** Sales Intelligence application.

## 1. Project Overview
- **Type**: Flask (Python) Web Application
- **Entry Point**: `app.py` (Development) | `app:create_app()` (Production)
- **Primary Port**: 8005 (can be changed via env)

## 2. Infrastructure Requirements
- **Python**: 3.10 or higher.
- **Redis**: Required for session management, caching, and background tasks.
- **DuckDB**: Local filesystem access required for analytics databases.
- **Disk Space**: Required for storing DuckDB files (configured via `APEX_SALES_DB_ROOT`).

## 3. Deployment Steps

### A. Environment Configuration
Create a `.env` file in the `apex/` directory. Required variables:

```bash
# Core
FLASK_SECRET_KEY=your-random-secret-key
FLASK_DEBUG=false

# Redis (Essential)
REDIS_HOST=your-redis-endpoint
REDIS_PORT=6379
REDIS_DB=0

# SAP HANA (Optional, for live data)
HANA_HOST=your-hana-host
HANA_PORT=30015
HANA_USER=your-user
HANA_PASSWORD=your-password

# AI / ML
OLLAMA_API_URL=http://your-ollama-host:11434/api/generate
OLLAMA_MODEL=qwen2.5:7b
GROQ_API_KEY=your-groq-key (optional, for PDF extraction)

# Paths
APEX_SALES_DB_ROOT=/path/to/writable/storage/apex_data
APEX_PROJECT_REGISTRY_DB=/path/to/writable/storage/project_registry.duckdb
```

### B. Installation
```bash
pip install -r requirements.txt
# Recommended for production:
pip install gunicorn
```

### C. Running the Application

#### Development / Testing:
```bash
python app.py
```

#### Production (using Gunicorn):
```bash
gunicorn --bind 0.0.0.0:8005 "app:create_app()"
```

## 4. Health Check
The application provides a built-in health check endpoint for Load Balancers (ALB/ELB):
- **URL**: `GET /health`
- **Response**: `200 OK` (if Redis/DuckDB are healthy), `503 Service Unavailable` (if degraded).

## 5. Security Notes
- Ensure `FLASK_SECRET_KEY` is set to a secure, random value.
- If using SAP HANA, ensure the connection is secure (TLS).
- The `/admin` routes are available and should be protected at the network or application level.

## 6. Common Troubleshooting
- **Redis Connection**: If Redis is unavailable, the app uses an in-memory fallback, but sessions will not persist across restarts.
- **DuckDB Persistence**: Ensure the directory specified in `APEX_SALES_DB_ROOT` has write permissions for the application user.
