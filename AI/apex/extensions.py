import fnmatch
import os

import redis

# Populated by init_extensions() — None until the app factory runs
redis_client = None
rag_redis_client = None
sales_llm = None
sales_visualization_service = None
sales_context_factory = None
workspace_manifest_service = None
project_registry_service = None
sap_api_service = None
tool_result_cache = None
limiter = None
conversation_store = None
daily_digest_service = None
quick_actions_service = None
telemetry_service = None
digest_scheduler = None
ml_service = None
rbac_service = None
error_logger = None


class RedisFallback:
    """Redis wrapper that silently falls back to an in-memory dict when Redis is unavailable."""

    def __init__(self, host="localhost", port=6379, db=0, decode=True):
        self._cache: dict = {}
        self.enabled = False
        try:
            self.client = redis.StrictRedis(
                host=host, port=port, db=db,
                decode_responses=decode,
                socket_connect_timeout=1,
                protocol=2,
            )
            self.client.ping()
            self.enabled = True
            print(f"[Redis] Connected at {host}:{port}")
        except Exception as e:
            print(f"[Redis] Unavailable ({e}). Using in-memory fallback.")

    def get(self, key):
        if self.enabled:
            try:
                return self.client.get(key)
            except Exception:
                pass
        return self._cache.get(key)

    def set(self, key, value, ex=None):
        if self.enabled:
            try:
                return self.client.set(key, value, ex=ex)
            except Exception:
                pass
        self._cache[key] = value
        return True

    def delete(self, key):
        if self.enabled:
            try:
                return self.client.delete(key)
            except Exception:
                pass
        self._cache.pop(key, None)

    def keys(self, pattern):
        if self.enabled:
            try:
                return self.client.keys(pattern)
            except Exception:
                pass
        return [k for k in self._cache if fnmatch.fnmatch(k, pattern)]


    def scan_iter(self, pattern):
        if self.enabled:
            try:
                return self.client.scan_iter(pattern)
            except Exception:
                pass
        return iter([k for k in self._cache if fnmatch.fnmatch(k, pattern)])

    def exists(self, key):
        if self.enabled:
            try:
                return self.client.exists(key)
            except Exception:
                pass
        return key in self._cache

    def expire(self, key, seconds):
        if self.enabled:
            try:
                return self.client.expire(key, seconds)
            except Exception:
                pass
        return True

    def hset(self, name, mapping=None, **kwargs):
        if self.enabled:
            try:
                return self.client.hset(name, mapping=mapping, **kwargs)
            except Exception:
                pass
        if name not in self._cache:
            self._cache[name] = {}
        if mapping:
            self._cache[name].update(mapping)
        self._cache[name].update(kwargs)

    def hgetall(self, name):
        if self.enabled:
            try:
                return self.client.hgetall(name)
            except Exception:
                pass
        return self._cache.get(name, {})


def init_extensions(app, config) -> None:
    """Initialise all service singletons. Called once from the app factory."""
    global redis_client, rag_redis_client, sales_llm, sales_visualization_service
    global sales_context_factory, workspace_manifest_service, project_registry_service
    global sap_api_service, tool_result_cache, limiter
    global conversation_store, daily_digest_service, quick_actions_service
    from services.error_logger import StructuredErrorLogger
    global telemetry_service, digest_scheduler, ml_service, error_logger, rbac_service

    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    from services.conversation_store import ConversationStore
    from services.daily_digest_service import DailyDigestService
    from services.digest_scheduler import DigestScheduler
    from services.llm_service import LLMService, ensure_ollama_running
    from services.project_registry_service import ProjectRegistryService
    from services.quick_actions_service import QuickActionsService
    from services.sales_context_service import SalesContextFactory
    from services.sap_api_service import SapApiService
    from services.telemetry_service import TelemetryService
    from services.tool_result_cache import ToolResultCache
    from services.visualization_service import VisualizationService
    from services.workspace_manifest_service import WorkspaceManifestService

    redis_client = RedisFallback(
        host=config.REDIS_HOST, port=config.REDIS_PORT,
        db=config.REDIS_DB, decode=True,
    )
    rag_redis_client = RedisFallback(
        host=config.REDIS_HOST, port=config.REDIS_PORT,
        db=config.REDIS_DB, decode=False,
    )

    sales_llm = LLMService(model=config.OLLAMA_MODEL, api_url=config.OLLAMA_API_URL)
    ensure_ollama_running()

    # Pre-warm JBL tracker cache in background so first chat query is instant
    import threading, logging as _log
    def _warm_jbl():
        try:
            from services import jbl_tracker_service as _jbl
            rows = _jbl._load_rows()
            _log.getLogger("apex").info("[Startup] JBL tracker cache warmed (%d rows)", len(rows))
        except Exception as _e:
            _log.getLogger("apex").warning("[Startup] JBL tracker pre-warm failed: %s", _e)
    threading.Thread(target=_warm_jbl, daemon=True).start()
    sales_visualization_service = VisualizationService()

    os.makedirs(config.SALES_DB_ROOT, exist_ok=True)
    registry_db = config.PROJECT_REGISTRY_DB or os.path.join(
        app.root_path, "data", "project_registry.duckdb"
    )

    sales_context_factory = SalesContextFactory(
        db_root=config.SALES_DB_ROOT,
        llm_service=sales_llm,
        visualization_service=sales_visualization_service,
        ml_service=None,
    )
    workspace_manifest_service = WorkspaceManifestService()
    project_registry_service = ProjectRegistryService(registry_db)
    sap_api_service = SapApiService()
    tool_result_cache = ToolResultCache(redis_client, default_ttl=300)

    conversation_store = ConversationStore(redis_client)
    quick_actions_service = QuickActionsService(redis_client)
    telemetry_service = TelemetryService(redis_client)

    # Build HANA connection factory from env (optional — digest degrades gracefully)
    def _hana_factory():
        try:
            import hdbcli.dbapi as hdbcli
            return hdbcli.connect(
                address=os.getenv("HANA_HOST", "localhost"),
                port=int(os.getenv("HANA_PORT", "30215")),
                user=os.getenv("HANA_USER", ""),
                password=os.getenv("HANA_PASSWORD", ""),
            )
        except Exception as exc:
            raise RuntimeError(f"HANA connect failed: {exc}") from exc

    daily_digest_service = DailyDigestService(redis_client, hana_conn_factory=_hana_factory)

    digest_recipients = [e.strip() for e in os.getenv("DIGEST_RECIPIENTS", "").split(",") if e.strip()]
    digest_scheduler = DigestScheduler(
        digest_service=daily_digest_service,
        redis_client=redis_client,
        recipients=digest_recipients,
    )

    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        storage_uri=f"redis://{config.REDIS_HOST}:{config.REDIS_PORT}",
        default_limits=[],
    )

    from services.ml_service import MLService
    ml_service = MLService(db_root=config.SALES_DB_ROOT)
    sales_context_factory.ml_service = ml_service

    import services.rbac_service as _rbac
    rbac_db = getattr(config, 'RBAC_DB', None) or os.path.join(app.root_path, 'data', 'rbac.db')
    _rbac.init_rbac(db_path=rbac_db)
    rbac_service = _rbac


    log_file = os.path.join(app.root_path, "logs", "apex_errors.log")
    error_logger = StructuredErrorLogger(log_file=log_file)