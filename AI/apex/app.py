"""Apex application factory.

All routes live in blueprints/. This module only wires Flask together.
"""
import logging
import os
from datetime import timedelta

from flask import Flask

from config import Config
from errors import register_error_handlers
from extensions import init_extensions


def create_app(config: Config | None = None) -> Flask:
    if config is None:
        config = Config()

    app = Flask(__name__)
    app.secret_key = config.FLASK_SECRET_KEY
    app.permanent_session_lifetime = timedelta(days=26)
    app.config["SESSION_PERMANENT"] = False
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("APP_BASE_URL", "").startswith("https")
    app.config["DEBUG"] = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # Initialise all service singletons (Redis, LLM, DuckDB, limiter, …)
    init_extensions(app, config)

    # Start background services
    from extensions import digest_scheduler
    digest_scheduler.start()

    # Register blueprints
    from blueprints.auth import auth_bp
    from blueprints.home import home_bp
    from blueprints.projects import projects_bp
    from blueprints.workspace import workspace_bp
    from blueprints.sap import sap_bp
    from blueprints.assistant import assistant_bp
    from blueprints.tools_bp import tools_bp
    from blueprints.ml import ml_bp
    from blueprints.autostock import autostock_bp
    from blueprints.inventiq import inventiq_bp
    from blueprints.livestock import livestock_bp
    from blueprints.pdf_extractor import pdf_extractor_bp
    from blueprints.inventory import inventory_bp
    from blueprints.tickets import tickets_bp
    from blueprints.admin import admin_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    for bp in (home_bp, projects_bp, workspace_bp, sap_bp, assistant_bp, tools_bp, ml_bp,
               autostock_bp, inventiq_bp, livestock_bp, pdf_extractor_bp, inventory_bp, tickets_bp):
        app.register_blueprint(bp)

    app.register_blueprint(admin_bp, url_prefix='/admin')



    # ── /health — system status endpoint ──────────────────────────────────────
    @app.route("/health")
    def health_check():
        import time as _time
        from flask import jsonify as _json
        import extensions as _ext

        checks = {}
        overall = "ok"

        # Redis
        try:
            rc = _ext.redis_client
            if rc and rc.enabled:
                rc.client.ping()
                checks["redis"] = {"status": "ok"}
            else:
                checks["redis"] = {"status": "fallback", "note": "in-memory mode"}
        except Exception as exc:
            checks["redis"] = {"status": "error", "error": str(exc)[:120]}
            overall = "degraded"

        # DuckDB (factory initialised?)
        try:
            if _ext.sales_context_factory:
                checks["duckdb"] = {"status": "ok"}
            else:
                checks["duckdb"] = {"status": "not_initialized"}
                overall = "degraded"
        except Exception as exc:
            checks["duckdb"] = {"status": "error", "error": str(exc)[:120]}
            overall = "degraded"

        # SAP Reports API
        try:
            import os as _os, requests as _req
            sap_url = _os.getenv("SAP_REPORTS_BASE_URL", "")
            if sap_url:
                t0 = _time.time()
                _req.head(sap_url, timeout=4, verify=False)
                checks["sap_api"] = {"status": "ok", "latency_ms": round((_time.time() - t0) * 1000)}
            else:
                checks["sap_api"] = {"status": "not_configured"}
        except Exception as exc:
            checks["sap_api"] = {"status": "unreachable", "error": str(exc)[:120]}

        # SAP HANA
        try:
            import os as _os
            hana_host = _os.getenv("HANA_HOST", "")
            checks["sap_hana"] = {
                "status": "configured" if hana_host else "not_configured",
                "host": hana_host or None,
            }
        except Exception:
            pass

        # ML Service
        try:
            checks["ml"] = {"status": "ok" if _ext.ml_service else "not_initialized"}
        except Exception:
            pass

        # Recent errors (last 5)
        try:
            if _ext.error_logger:
                recent = _ext.error_logger.recent_errors(limit=5)
                checks["recent_errors"] = {"count": len(recent), "latest": recent[0]["ts"] if recent else None}
        except Exception:
            pass

        http_code = 200 if overall == "ok" else 503
        return _json({"status": overall, "checks": checks}), http_code


    register_error_handlers(app)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    return app




if __name__ == "__main__":
    _app = create_app()
    _app.run(host="0.0.0.0", port=8005, debug=False, threaded=True)


