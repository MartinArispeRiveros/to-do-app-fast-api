import logging
from typing import List, Optional
from bson import ObjectId
from datetime import datetime, timezone
from pymongo import ReturnDocument
from models import TodoCreate, TodoUpdate, TodoResponse
from database import get_todos_collection

logger = logging.getLogger(__name__)
VALID_PRIORITIES = ("low", "medium", "high")


def _bson_utc_now() -> datetime:
    """Return current UTC datetime truncated to millisecond precision."""
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def _ensure_utc(value):
    """Normalize naive or offset-aware datetimes to timezone-aware UTC."""
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class TodoCRUD:
    @staticmethod
    async def create_todo(todo_data: TodoCreate) -> TodoResponse:
        """Create a new todo"""
        collection = await get_todos_collection()
        
        # Create todo document
        now = _bson_utc_now()
        todo_dict = todo_data.model_dump()
        todo_dict["created_at"] = now
        todo_dict["updated_at"] = now
        
        # Insert into database
        result = await collection.insert_one(todo_dict)
        todo_dict["_id"] = result.inserted_id
        
        return TodoCRUD._format_todo_response(todo_dict)
    
    @staticmethod
    async def get_todo(todo_id: str) -> Optional[TodoResponse]:
        """Get a todo by ID"""
        if not ObjectId.is_valid(todo_id):
            return None
            
        collection = await get_todos_collection()
        todo = await collection.find_one({"_id": ObjectId(todo_id)})
        
        if todo:
            return TodoCRUD._format_todo_response(todo)
        return None
    
    @staticmethod
    async def get_todos(
        skip: int = 0, 
        limit: int = 100, 
        completed: Optional[bool] = None,
        priority: Optional[str] = None
    ) -> List[TodoResponse]:
        """Get todos with optional filtering"""
        collection = await get_todos_collection()
        
        # Build filter
        filter_dict = {}
        if completed is not None:
            filter_dict["completed"] = completed
        if priority == "medium":
            # Include legacy/invalid priority values that _format_todo_response defaults to "medium"
            filter_dict["priority"] = {"$nin": ["low", "high"]}
        elif priority:
            filter_dict["priority"] = priority
        
        # Query with pagination
        cursor = collection.find(filter_dict).skip(skip).limit(limit).sort("created_at", -1)
        todos = await cursor.to_list(length=limit)
        
        return [TodoCRUD._format_todo_response(todo) for todo in todos]
    
    @staticmethod
    async def update_todo(todo_id: str, todo_update: TodoUpdate) -> Optional[TodoResponse]:
        """Update a todo"""
        if not ObjectId.is_valid(todo_id):
            return None
            
        collection = await get_todos_collection()
        
        existing_todo = await collection.find_one({"_id": ObjectId(todo_id)})
        if not existing_todo:
            return None

        # Build update document (include explicitly passed None values to allow clearing optional fields)
        update_dict = todo_update.model_dump(exclude_unset=True)
        changed_fields = {
            k: v for k, v in update_dict.items()
            if existing_todo.get(k) != v
        }
        if not changed_fields:
            return TodoCRUD._format_todo_response(existing_todo)

        changed_fields["updated_at"] = _bson_utc_now()
        
        # Atomically update and fetch the document
        updated_todo = await collection.find_one_and_update(
            {"_id": ObjectId(todo_id)},
            {"$set": changed_fields},
            return_document=ReturnDocument.AFTER
        )
        
        if updated_todo:
            return TodoCRUD._format_todo_response(updated_todo)
        
        return None
    
    @staticmethod
    async def delete_todo(todo_id: str) -> bool:
        """Delete a todo"""
        if not ObjectId.is_valid(todo_id):
            return False
            
        collection = await get_todos_collection()
        result = await collection.delete_one({"_id": ObjectId(todo_id)})
        
        return result.deleted_count > 0
    
    @staticmethod
    async def get_todos_count(completed: Optional[bool] = None) -> int:
        """Get total count of todos"""
        collection = await get_todos_collection()
        
        filter_dict = {}
        if completed is not None:
            filter_dict["completed"] = completed
            
        return await collection.count_documents(filter_dict)

    @staticmethod
    async def get_todos_stats() -> dict:
        """Get todo completion statistics in a single atomic aggregation"""
        collection = await get_todos_collection()
        pipeline = [
            {
                "$group": {
                    "_id": None,
                    "total": {"$sum": 1},
                    "completed": {
                        "$sum": {"$cond": [{"$eq": ["$completed", True]}, 1, 0]}
                    },
                }
            }
        ]
        results = await collection.aggregate(pipeline).to_list(length=1)
        if not results:
            return {
                "total": 0,
                "completed": 0,
                "pending": 0,
                "completion_rate": 0,
            }

        total = results[0]["total"]
        completed = results[0]["completed"]
        pending = total - completed
        return {
            "total": total,
            "completed": completed,
            "pending": pending,
            "completion_rate": round((completed / total * 100) if total > 0 else 0, 2),
        }
    
    @staticmethod
    def _format_todo_response(todo_doc: dict) -> TodoResponse:
        """Format MongoDB document to TodoResponse"""
        raw_priority = todo_doc.get("priority")
        if raw_priority in VALID_PRIORITIES:
            priority = raw_priority
        else:
            logger.warning(
                "Todo %s has invalid priority %r; defaulting to 'medium'",
                todo_doc.get("_id"),
                raw_priority,
            )
            priority = "medium"
        return TodoResponse(
            id=str(todo_doc["_id"]),
            title=todo_doc["title"],
            description=todo_doc.get("description"),
            completed=todo_doc["completed"],
            priority=priority,
            due_date=todo_doc.get("due_date"),
            tags=todo_doc.get("tags", []),
            created_at=_ensure_utc(todo_doc["created_at"]),
            updated_at=_ensure_utc(todo_doc["updated_at"]),
        )
