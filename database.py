import asyncio
import os
from urllib.parse import urlsplit, urlunsplit
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.server_api import ServerApi
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Database:
    client: AsyncIOMotorClient = None
    database = None

# Database instance
db = Database()

_connect_lock = None
_connect_lock_loop = None


def _get_connect_lock() -> asyncio.Lock:
    global _connect_lock, _connect_lock_loop
    loop = asyncio.get_running_loop()
    if _connect_lock is None or _connect_lock_loop is not loop:
        _connect_lock = asyncio.Lock()
        _connect_lock_loop = loop
    return _connect_lock


def _redact_mongodb_url(mongodb_url: str) -> str:
    """Mask password in MongoDB URL before logging"""
    try:
        parts = urlsplit(mongodb_url)
        if parts.password is None:
            return mongodb_url
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parts.port}" if parts.port else ""
        user = f"{parts.username}:***@" if parts.username else "***@"
        return urlunsplit((parts.scheme, f"{user}{host}{port}", parts.path, parts.query, parts.fragment))
    except Exception:
        return "<redacted>"


async def get_database():
    """Get database instance"""
    return db.database


async def connect_to_mongo(max_retries: int = None, retry_delay: float = None) -> bool:
    """Create database connection with retry support"""
    mongodb_url = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
    database_name = os.getenv("DATABASE_NAME", "todo_app")
    retries = max_retries if max_retries is not None else int(os.getenv("MONGODB_MAX_RETRIES", "3"))
    delay = retry_delay if retry_delay is not None else float(os.getenv("MONGODB_RETRY_DELAY", "2"))

    retries = max(1, retries)
    safe_url = _redact_mongodb_url(mongodb_url)

    async with _get_connect_lock():
        if db.client is not None and db.database is not None:
            try:
                await db.client.admin.command("ping")
                return True
            except Exception:
                db.client.close()
                db.client = None
                db.database = None

        last_error = None
        for attempt in range(1, retries + 1):
            print(f"Attempting to connect to MongoDB at {safe_url} (attempt {attempt}/{retries})")
            client = None
            try:
                client = AsyncIOMotorClient(
                    mongodb_url,
                    server_api=ServerApi('1'),
                    serverSelectionTimeoutMS=5000  # 5 second timeout
                )
                await client.admin.command('ping')
                db.client = client
                db.database = client[database_name]
                print("✅ Successfully connected to MongoDB!")
                return True
            except Exception as e:
                last_error = e
                if client is not None:
                    client.close()
                if attempt < retries and delay > 0:
                    await asyncio.sleep(delay)

        print(f"⚠️  Warning: Could not connect to MongoDB: {last_error}")
        print("📝 The API will start without database functionality.")
        print("💡 To enable database features:")
        print("   1. Install and start MongoDB locally, OR")
        print("   2. Update MONGODB_URL in .env with a cloud MongoDB connection string")
        db.client = None
        db.database = None
        return False


async def ping_database() -> bool:
    """Verify live MongoDB connectivity, attempting to reconnect if disconnected"""
    if db.client is None or db.database is None:
        return await connect_to_mongo(max_retries=1, retry_delay=0)

    try:
        await db.client.admin.command("ping")
        return True
    except Exception:
        return False


async def close_mongo_connection():
    """Close database connection"""
    if db.client:
        db.client.close()
        db.client = None
        db.database = None
        print("Disconnected from MongoDB")

# Collections
async def get_todos_collection():
    """Get todos collection"""
    database = await get_database()
    return database.todos
