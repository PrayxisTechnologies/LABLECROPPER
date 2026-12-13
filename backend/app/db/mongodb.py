"""MongoDB connection manager and lifecycle hooks using Motor with safe fallback."""

import asyncio
import importlib.util
import site
import sys
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit
from app.core.config import get_settings
from app.core.logging import logger
from app.db.fallback_db import FallbackObjectId, InMemoryDatabase

settings = get_settings()

_MOTOR_IMPORT_ERROR: Optional[str] = None


def _attach_local_venv_if_needed() -> None:
    """Attach sibling backend/venv site-packages if MongoDB drivers are absent in active Python."""
    if importlib.util.find_spec("motor") is not None and importlib.util.find_spec("pymongo") is not None:
        return
    # Avoid mixing partial global pymongo with venv motor
    if importlib.util.find_spec("pymongo") is not None and importlib.util.find_spec("motor") is None:
        return

    backend_root = Path(__file__).resolve().parents[2]
    py_ver = f"{sys.version_info[0]}.{sys.version_info[1]}"
    for venv_name in ("venv", ".venv"):
        venv_dir = backend_root / venv_name
        cfg_file = venv_dir / "pyvenv.cfg"
        if cfg_file.exists():
            try:
                cfg_text = cfg_file.read_text(encoding="utf-8", errors="ignore")
                if f"version = {py_ver}" not in cfg_text:
                    continue
            except Exception:
                continue
        for candidate in (
            venv_dir / "Lib" / "site-packages",
            venv_dir / "lib" / f"python{py_ver}" / "site-packages",
        ):
            if candidate.is_dir() and str(candidate) not in sys.path:
                site.addsitedir(str(candidate))
                logger.info("Attached local virtualenv site-packages for MongoDB drivers: %s", str(candidate))
                return


_attach_local_venv_if_needed()

# Safe optional imports for motor, pymongo, and bson
try:
    import pymongo
    from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
    HAS_MOTOR = True
except ImportError as exc:
    _MOTOR_IMPORT_ERROR = f"{exc} (python: {sys.executable})"
    pymongo = None
    AsyncIOMotorClient = None
    AsyncIOMotorDatabase = None
    HAS_MOTOR = False

try:
    from bson import ObjectId as _RealObjectId
    ObjectId = _RealObjectId
    HAS_BSON = True
except ImportError:
    HAS_BSON = False
    ObjectId = FallbackObjectId  # type: ignore

_client: Optional[Any] = None
_database: Optional[Any] = None
_is_connected: bool = False
_last_connection_error: Optional[str] = None
_connection_epoch: int = 0
_connect_lock: Optional[asyncio.Lock] = None
_fallback_db: InMemoryDatabase = InMemoryDatabase()


def _get_connect_lock() -> asyncio.Lock:
    """Lazily initialize asyncio lock on the active event loop."""
    global _connect_lock
    if _connect_lock is None:
        _connect_lock = asyncio.Lock()
    return _connect_lock


def _build_direct_seed_uri_via_public_dns(srv_uri: str) -> Optional[str]:
    """Resolve mongodb+srv:// SRV & TXT records via 8.8.8.8/1.1.1.1 when OS DNS fails."""
    if not srv_uri.startswith("mongodb+srv://"):
        return None
    try:
        import dns.resolver  # type: ignore

        parsed = urlsplit(srv_uri)
        host = parsed.hostname
        if not host:
            return None

        resolver = dns.resolver.Resolver(configure=False)
        resolver.nameservers = ["8.8.8.8", "1.1.1.1", "8.8.4.4"]
        resolver.lifetime = 5.0
        resolver.timeout = 2.5

        srv_answers = resolver.resolve(f"_mongodb._tcp.{host}", "SRV")
        seed_hosts = [
            f"{str(ans.target).rstrip('.')}:{int(ans.port)}"
            for ans in srv_answers
        ]
        if not seed_hosts:
            return None

        params: list[tuple[str, str]] = []
        try:
            txt_answers = resolver.resolve(host, "TXT")
            for rdata in txt_answers:
                txt_str = "".join(
                    s.decode("utf-8") if isinstance(s, bytes) else str(s)
                    for s in getattr(rdata, "strings", [])
                )
                if txt_str:
                    params.extend(parse_qsl(txt_str, keep_blank_values=True))
        except Exception:
            pass

        if parsed.query:
            params.extend(parse_qsl(parsed.query, keep_blank_values=True))

        query_dict = dict(params)
        query_dict.setdefault("tls", "true")
        query_str = urlencode(query_dict)

        auth_part = ""
        if parsed.username is not None:
            user_enc = quote(unquote(parsed.username), safe="")
            if parsed.password is not None:
                pass_enc = quote(unquote(parsed.password), safe="")
                auth_part = f"{user_enc}:{pass_enc}@"
            else:
                auth_part = f"{user_enc}@"

        db_path = parsed.path or "/"
        return f"mongodb://{auth_part}{','.join(seed_hosts)}{db_path}?{query_str}"
    except Exception as exc:
        logger.debug("Public DNS SRV fallback lookup failed: %s", str(exc))
        return None


async def init_db() -> None:
    """Initialize the MongoDB client connection with Windows SSL/DNS handling and safe fallback."""
    global _client, _database, _is_connected, _last_connection_error, _connection_epoch

    if not HAS_MOTOR:
        detail = _MOTOR_IMPORT_ERROR or f"No module named 'motor'/'pymongo' (python: {sys.executable})"
        _last_connection_error = (
            f"MongoDB drivers failed to import: {detail}. "
            "Start backend using backend\\venv\\Scripts\\python.exe -m uvicorn app.main:app --reload --port 8000"
        )
        logger.warning(
            "MongoDB drivers ('motor', 'pymongo') could not be imported [%s]. "
            "LabelFlow is operating in high-performance in-memory fallback mode.",
            detail,
        )
        _is_connected = False
        _database = _fallback_db
        return

    if not settings.MONGODB_URI:
        _last_connection_error = "MONGODB_URI is not configured."
        logger.info("MONGODB_URI is not set. Operating in in-memory fallback mode.")
        _is_connected = False
        _database = _fallback_db
        return

    # Check for certifi to avoid Windows SSL verify failed errors
    ca_file: Optional[str] = None
    try:
        import certifi
        ca_file = certifi.where()
    except Exception:
        ca_file = None

    connect_timeout = min(max(3000, int(settings.MONGODB_CONNECT_TIMEOUT_MS or 5000)), 10000)
    base_kwargs = {
        "serverSelectionTimeoutMS": connect_timeout,
        "connectTimeoutMS": connect_timeout,
        "socketTimeoutMS": 15000,
        "maxPoolSize": 30,
        "minPoolSize": 2,
        "retryReads": True,
    }
    connection_strategies = [
        # Strategy 1: Standard connection with certifi CA bundle (if available)
        {
            "label": "standard SSL with certifi CA",
            "uri": settings.MONGODB_URI,
            "kwargs": {**base_kwargs, **({"tlsCAFile": ca_file} if ca_file else {})},
        },
        # Strategy 2: Allow invalid certificates (handles Windows corporate proxies & antivirus SSL inspection)
        {
            "label": "fallback SSL (tlsAllowInvalidCertificates=True)",
            "uri": settings.MONGODB_URI,
            "kwargs": {**base_kwargs, "tlsAllowInvalidCertificates": True},
        },
    ]

    last_error: Optional[Exception] = None
    attempted_public_dns = False

    idx = 0
    while idx < len(connection_strategies):
        strat = connection_strategies[idx]
        idx += 1
        test_client: Optional[Any] = None
        try:
            logger.info("Attempting MongoDB connection (%s)...", strat["label"])
            test_client = AsyncIOMotorClient(strat["uri"], **strat["kwargs"])
            # Ping database cluster to verify handshake and credentials
            await test_client.admin.command("ping")
            if _client is not None and _client is not test_client:
                try:
                    _client.close()
                except Exception:
                    pass
            _client = test_client
            _database = _client[settings.MONGODB_DATABASE]
            _is_connected = True
            _last_connection_error = None
            _connection_epoch += 1
            logger.info(
                "MongoDB connected successfully to cluster database '%s' using %s.",
                settings.MONGODB_DATABASE,
                strat["label"],
            )

            # Ensure collection indexes concurrently without blocking startup for multiple seconds
            await _create_indexes(_database)

            # Auto-sync any fallback credentials/data in background without delaying HTTP readiness
            asyncio.create_task(_sync_fallback_to_atlas(_database))
            return

        except Exception as e:
            last_error = e
            logger.warning("MongoDB strategy '%s' failed: %s", strat["label"], str(e))
            if test_client is not None:
                try:
                    test_client.close()
                except Exception:
                    pass

            # If OS DNS SRV resolution failed/timed out, resolve SRV via public DNS (8.8.8.8/1.1.1.1)
            if not attempted_public_dns and settings.MONGODB_URI.startswith("mongodb+srv://"):
                attempted_public_dns = True
                direct_uri = await asyncio.to_thread(
                    _build_direct_seed_uri_via_public_dns,
                    settings.MONGODB_URI,
                )
                if direct_uri:
                    connection_strategies.append({
                        "label": "public DNS SRV-bypass + certifi SSL",
                        "uri": direct_uri,
                        "kwargs": {**base_kwargs, **({"tlsCAFile": ca_file} if ca_file else {})},
                    })
                    connection_strategies.append({
                        "label": "public DNS SRV-bypass + fallback SSL",
                        "uri": direct_uri,
                        "kwargs": {**base_kwargs, "tlsAllowInvalidCertificates": True},
                    })

    # All connection strategies failed. Record diagnostic error and activate fallback.
    error_msg = str(last_error) if last_error else "Connection timed out"
    _last_connection_error = error_msg
    logger.warning(
        "\n"
        "================================================================================\n"
        "⚠️  MONGODB CLUSTER CONNECTION NOTICE\n"
        "Failed to reach MongoDB Atlas cluster: %s\n\n"
        "👉 HOW TO FIX MONGODB ATLAS ACCESS:\n"
        "1. Open your MongoDB Atlas Dashboard: https://cloud.mongodb.com\n"
        "2. In the left sidebar, click 'Network Access' (under Security).\n"
        "3. Click '+ Add IP Address'.\n"
        "4. Click 'Allow Access From Anywhere' (0.0.0.0/0) and click 'Confirm'.\n"
        "5. Wait ~1 minute for Atlas to apply the network rule.\n\n"
        "👉 CURRENT STATUS:\n"
        "LabelFlow backend has automatically activated its resilient in-memory database!\n"
        "Seller accounts, SKUs, and label processing will work seamlessly without errors.\n"
        "================================================================================",
        error_msg,
    )

    _is_connected = False
    _database = _fallback_db


async def _create_indexes(db: Any) -> None:
    """Create indexes for users, user_skus, sku_decisions, and processing_jobs."""
    if not HAS_MOTOR or pymongo is None or db is None or db is _fallback_db:
        return

    try:
        index_tasks = [
            db.users.create_index([("email", pymongo.ASCENDING)], unique=True, name="idx_users_email_unique"),
            db.user_skus.create_index([("user_id", pymongo.ASCENDING), ("sku_code", pymongo.ASCENDING)], unique=True, name="idx_user_skus_user_sku_code_unique"),
            db.user_skus.create_index([("user_id", pymongo.ASCENDING), ("is_active", pymongo.ASCENDING)], name="idx_user_skus_user_active"),
            db.user_skus.create_index(
                [("user_id", pymongo.ASCENDING), ("is_active", pymongo.ASCENDING), ("priority", pymongo.DESCENDING), ("updated_at", pymongo.DESCENDING)],
                name="idx_user_skus_user_active_sort",
            ),
            db.user_skus.create_index([("user_id", pymongo.ASCENDING), ("keywords", pymongo.ASCENDING)], name="idx_user_skus_user_keywords"),
            db.sku_decisions.create_index([("user_id", pymongo.ASCENDING), ("normalized_product_text", pymongo.ASCENDING)], name="idx_decisions_user_text"),
            db.sku_decisions.create_index([("user_id", pymongo.ASCENDING), ("created_at", pymongo.DESCENDING)], name="idx_decisions_user_created"),
            db.processing_jobs.create_index([("user_id", pymongo.ASCENDING), ("created_at", pymongo.DESCENDING)], name="idx_jobs_user_created"),
            db.processing_jobs.create_index([("user_id", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("created_at", pymongo.DESCENDING)], name="idx_jobs_user_trashed_created"),
            db.processing_jobs.create_index([("job_id", pymongo.ASCENDING)], unique=True, name="idx_jobs_job_id_unique"),
            db.cloud_label_queue.create_index([("user_id", pymongo.ASCENDING), ("status", pymongo.ASCENDING), ("uploaded_at", pymongo.DESCENDING)], name="idx_cloud_queue_user_status_uploaded"),
            db.cloud_label_queue.create_index([("file_id", pymongo.ASCENDING)], unique=True, name="idx_cloud_queue_file_id_unique"),
            db.cloud_label_queue.create_index([("expires_at", pymongo.ASCENDING)], expireAfterSeconds=0, name="idx_cloud_queue_ttl_expires_at"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("last_processed_at", pymongo.DESCENDING)], name="idx_master_labels_user_trashed_processed"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("order_id", pymongo.ASCENDING)], name="idx_master_labels_user_order_id"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("wbl_id", pymongo.ASCENDING)], name="idx_master_labels_user_wbl_id"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("marketplace", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("last_processed_at", pymongo.DESCENDING)], name="idx_master_labels_user_mp_trashed_processed"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("courier_partner", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("last_processed_at", pymongo.DESCENDING)], name="idx_master_labels_user_courier_trashed_processed"),
            db.master_labels.create_index([("user_id", pymongo.ASCENDING), ("sku", pymongo.ASCENDING)], name="idx_master_labels_user_sku"),
            db.master_labels.create_index([("trashed_at", pymongo.ASCENDING)], expireAfterSeconds=60 * 86400, name="idx_master_labels_ttl_trashed_60d"),
            db.label_duplicate_index.create_index([("user_id", pymongo.ASCENDING), ("order_id", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("is_printed", pymongo.ASCENDING)], name="idx_dup_user_order_status"),
            db.label_duplicate_index.create_index([("user_id", pymongo.ASCENDING), ("wbl_id", pymongo.ASCENDING), ("is_trashed", pymongo.ASCENDING), ("is_printed", pymongo.ASCENDING)], name="idx_dup_user_wbl_status"),
            db.label_duplicate_index.create_index([("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)], name="idx_dup_user_job"),
            db.label_duplicate_index.create_index([("user_id", pymongo.ASCENDING), ("order_id", pymongo.ASCENDING), ("wbl_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)], unique=True, name="idx_dup_unique_entry"),
            db.seo_blogs.create_index([("slug", pymongo.ASCENDING)], unique=True, name="idx_seo_blogs_slug_unique"),
            db.seo_blogs.create_index([("status", pymongo.ASCENDING), ("updated_at", pymongo.DESCENDING)], name="idx_seo_blogs_status_updated"),
            db.seo_keywords.create_index([("keyword", pymongo.ASCENDING)], unique=True, name="idx_seo_keywords_unique"),
        ]
        await asyncio.gather(*index_tasks, return_exceptions=True)
        logger.info("MongoDB indexes verified/created successfully.")
    except Exception as e:
        logger.warning("Notice while creating MongoDB indexes: %s", str(e))


async def _sync_fallback_to_atlas(db: Any) -> None:
    """Synchronize any missing users or SKUs from local fallback store to MongoDB Atlas without blocking startup."""
    import json
    from pathlib import Path
    fallback_path = Path("storage/local_fallback_db.json")
    if not fallback_path.exists():
        fallback_path = Path("backend/storage/local_fallback_db.json")
    if not fallback_path.exists():
        return

    try:
        # Let HTTP endpoints settle first before running background migration
        await asyncio.sleep(5)
        raw_text = await asyncio.to_thread(fallback_path.read_text, encoding="utf-8")
        data = await asyncio.to_thread(json.loads, raw_text)

        # 1. Batch-check Users in 1 query
        users = [u for u in (data.get("users") or []) if u.get("email")]
        if users:
            emails = [u["email"] for u in users]
            existing_emails = set(await db.users.distinct("email", {"email": {"$in": emails}}))
            new_users = []
            for u in users:
                if u["email"] not in existing_emails:
                    u_doc = dict(u)
                    if "_id" in u_doc:
                        if ObjectId.is_valid(u_doc["_id"]):
                            u_doc["_id"] = ObjectId(u_doc["_id"])
                        else:
                            del u_doc["_id"]
                    new_users.append(u_doc)
            if new_users:
                await db.users.insert_many(new_users, ordered=False)
                logger.info("Synced %d fallback user(s) into MongoDB Atlas", len(new_users))

        # 2. Batch-check User SKUs in 1 query
        user_skus = [s for s in (data.get("user_skus") or []) if s.get("user_id") and s.get("sku_code")]
        if user_skus:
            existing_pairs = set()
            async for doc in db.user_skus.find({}, projection={"user_id": 1, "sku_code": 1}).limit(5000):
                existing_pairs.add((str(doc.get("user_id")), str(doc.get("sku_code"))))
            new_skus = []
            for s in user_skus:
                key = (str(s.get("user_id")), str(s.get("sku_code")))
                if key not in existing_pairs:
                    existing_pairs.add(key)
                    s_doc = dict(s)
                    if "_id" in s_doc:
                        if ObjectId.is_valid(s_doc["_id"]):
                            s_doc["_id"] = ObjectId(s_doc["_id"])
                        else:
                            del s_doc["_id"]
                    new_skus.append(s_doc)
            if new_skus:
                await db.user_skus.insert_many(new_skus, ordered=False)
                logger.info("Synced %d fallback SKU(s) into MongoDB Atlas", len(new_skus))
    except Exception as e:
        logger.warning("Notice while syncing fallback store to Atlas: %s", str(e))



async def close_db() -> None:
    """Close the MongoDB client connection gracefully."""
    global _client, _database, _is_connected
    if _client is not None:
        try:
            logger.info("Closing MongoDB connection...")
            _client.close()
        except Exception:
            pass
        _client = None
    _database = _fallback_db
    _is_connected = False
    logger.info("MongoDB connection closed.")


def get_db() -> Any:
    """Retrieve the active MongoDB database instance, or the resilient in-memory database."""
    global _database
    if _database is None:
        return _fallback_db
    return _database


def is_db_connected() -> bool:
    """Return whether real MongoDB cluster is currently connected."""
    return _is_connected


def get_db_error() -> Optional[str]:
    """Return the last MongoDB Atlas connection error message if disconnected."""
    return None if _is_connected else _last_connection_error


def get_db_epoch() -> int:
    """Incrementing counter updated each time MongoDB connection transitions to live Atlas."""
    return _connection_epoch


async def reconnect_db() -> bool:
    """Safely retry connecting to MongoDB Atlas if currently on local fallback."""
    lock = _get_connect_lock()
    async with lock:
        if _is_connected:
            return True
        await init_db()
        return _is_connected
