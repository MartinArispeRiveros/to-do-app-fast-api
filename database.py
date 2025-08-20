import os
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

async def get_database():
    """Get database instance"""
    return db.database

async def connect_to_mongo():
    """Create database connection"""
    mongodb_url = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
    database_name = os.getenv("DATABASE_NAME", "todo_app")
    
    print(f"Attempting to connect to MongoDB at {mongodb_url}")
    
    try:
        # Create client with server API version
        db.client = AsyncIOMotorClient(
            mongodb_url,
            server_api=ServerApi('1'),
            serverSelectionTimeoutMS=5000  # 5 second timeout
        )
        
        # Get database
        db.database = db.client[database_name]
        
        # Test the connection
        await db.client.admin.command('ping')
        print("✅ Successfully connected to MongoDB!")
        return True
    except Exception as e:
        print(f"⚠️  Warning: Could not connect to MongoDB: {e}")
        print("📝 The API will start without database functionality.")
        print("💡 To enable database features:")
        print("   1. Install and start MongoDB locally, OR")
        print("   2. Update MONGODB_URL in .env with a cloud MongoDB connection string")
        db.client = None
        db.database = None
        return False

async def close_mongo_connection():
    """Close database connection"""
    if db.client:
        db.client.close()
        print("Disconnected from MongoDB")

# Collections
async def get_todos_collection():
    """Get todos collection"""
    database = await get_database()
    return database.todos
