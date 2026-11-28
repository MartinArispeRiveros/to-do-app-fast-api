from fastapi import FastAPI, HTTPException, Depends, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from typing import List, Optional
import logging
import os
from dotenv import load_dotenv

from database import connect_to_mongo, close_mongo_connection, ping_database
from models import Priority, TodoCreate, TodoUpdate, TodoResponse
from crud import TodoCRUD

logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

DEFAULT_CORS_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]


def get_cors_settings(
    raw_origins: Optional[str] = None,
    raw_allow_credentials: Optional[str] = None,
) -> tuple[List[str], bool]:
    """Parse CORS settings safely without combining wildcard '*' and allow_credentials=True."""
    origins_value = os.getenv("CORS_ORIGINS") if raw_origins is None else raw_origins
    if origins_value is None or not origins_value.strip():
        origins = list(DEFAULT_CORS_ORIGINS)
    else:
        origins = [
            cleaned
            for origin in origins_value.split(",")
            if (cleaned := origin.strip().rstrip("/"))
        ]
        if not origins:
            origins = list(DEFAULT_CORS_ORIGINS)

    creds_value = (
        os.getenv("CORS_ALLOW_CREDENTIALS", "true")
        if raw_allow_credentials is None
        else raw_allow_credentials
    )
    allow_credentials = creds_value.strip().lower() == "true"

    if "*" in origins:
        if allow_credentials:
            logger.warning(
                "CORS_ORIGINS contains wildcard '*'; disabling allow_credentials per CORS spec"
            )
        allow_credentials = False

    return origins, allow_credentials


def configure_cors(
    target_app: FastAPI,
    raw_origins: Optional[str] = None,
    raw_allow_credentials: Optional[str] = None,
) -> tuple[List[str], bool]:
    """Attach CORSMiddleware to a FastAPI app using validated CORS settings."""
    cors_origins, cors_allow_credentials = get_cors_settings(
        raw_origins=raw_origins,
        raw_allow_credentials=raw_allow_credentials,
    )
    target_app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=cors_allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return cors_origins, cors_allow_credentials


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    db_connected = await connect_to_mongo()
    app.state.db_connected = db_connected
    yield
    # Shutdown
    await close_mongo_connection()

# Create FastAPI app
app = FastAPI(
    title="Todo API",
    description="A FastAPI backend for a todo application with MongoDB",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
configure_cors(app)

# Helper function to check database availability
async def check_database_available(request: Request):
    """Check if database is available, attempting to reconnect if disconnected"""
    if not getattr(request.app.state, 'db_connected', False):
        connected = await connect_to_mongo(max_retries=1, retry_delay=0)
        request.app.state.db_connected = connected
        if not connected:
            raise HTTPException(
                status_code=503, 
                detail="Database is not available. Please check MongoDB connection."
            )

# Health check endpoint
@app.get("/", tags=["Health"])
async def root():
    """Health check endpoint"""
    return {
        "message": "Todo API is running!",
        "status": "healthy",
        "version": "1.0.0"
    }

@app.get("/health", tags=["Health"])
async def health_check():
    """Detailed health check"""
    db_connected = await ping_database()
    app.state.db_connected = db_connected
    if not db_connected:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": "disconnected",
                "api": "running"
            }
        )
    return {
        "status": "healthy",
        "database": "connected",
        "api": "running"
    }

# Todo endpoints
@app.post("/todos", response_model=TodoResponse, tags=["Todos"])
async def create_todo(todo: TodoCreate, request: Request):
    """Create a new todo"""
    await check_database_available(request)
    try:
        return await TodoCRUD.create_todo(todo)
    except Exception:
        logger.exception("Error creating todo")
        raise HTTPException(status_code=500, detail="Error creating todo")

@app.get("/todos", response_model=List[TodoResponse], tags=["Todos"])
async def get_todos(
    request: Request,
    skip: int = Query(0, ge=0, description="Number of todos to skip"),
    limit: int = Query(100, ge=1, le=1000, description="Number of todos to return"),
    completed: Optional[bool] = Query(None, description="Filter by completion status"),
    priority: Optional[Priority] = Query(None, description="Filter by priority (low, medium, high)")
):
    """Get todos with optional filtering and pagination"""
    await check_database_available(request)
    try:
        return await TodoCRUD.get_todos(skip=skip, limit=limit, completed=completed, priority=priority)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error fetching todos")
        raise HTTPException(status_code=500, detail="Error fetching todos")

@app.get("/todos/{todo_id}", response_model=TodoResponse, tags=["Todos"])
async def get_todo(todo_id: str, request: Request):
    """Get a specific todo by ID"""
    await check_database_available(request)
    try:
        todo = await TodoCRUD.get_todo(todo_id)
        if not todo:
            raise HTTPException(status_code=404, detail="Todo not found")
        return todo
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error fetching todo %s", todo_id)
        raise HTTPException(status_code=500, detail="Error fetching todo")

@app.put("/todos/{todo_id}", response_model=TodoResponse, tags=["Todos"])
async def update_todo(todo_id: str, todo_update: TodoUpdate, request: Request):
    """Update a todo"""
    await check_database_available(request)
    try:
        todo = await TodoCRUD.update_todo(todo_id, todo_update)
        if not todo:
            raise HTTPException(status_code=404, detail="Todo not found")
        return todo
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error updating todo %s", todo_id)
        raise HTTPException(status_code=500, detail="Error updating todo")

@app.delete("/todos/{todo_id}", tags=["Todos"])
async def delete_todo(todo_id: str, request: Request):
    """Delete a todo"""
    await check_database_available(request)
    try:
        success = await TodoCRUD.delete_todo(todo_id)
        if not success:
            raise HTTPException(status_code=404, detail="Todo not found")
        return {"message": "Todo deleted successfully"}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error deleting todo %s", todo_id)
        raise HTTPException(status_code=500, detail="Error deleting todo")

@app.get("/todos/stats/count", tags=["Statistics"])
async def get_todos_stats(request: Request):
    """Get todo statistics"""
    await check_database_available(request)
    try:
        return await TodoCRUD.get_todos_stats()
    except Exception:
        logger.exception("Error fetching todo stats")
        raise HTTPException(status_code=500, detail="Error fetching stats")

if __name__ == "__main__":
    import uvicorn
    
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", 8000))
    debug = os.getenv("DEBUG", "True").lower() == "true"
    
    uvicorn.run(
        "main:app",
        host=host,
        port=port,
        reload=debug
    )
