# Todo App FastAPI Backend

A modern FastAPI backend for a todo application with MongoDB integration.

## Features

- **FastAPI Framework**: High-performance, easy-to-use Python web framework
- **MongoDB Integration**: Async MongoDB operations using Motor
- **CRUD Operations**: Complete Create, Read, Update, Delete functionality
- **Data Validation**: Pydantic models for request/response validation
- **Environment Configuration**: Configurable via environment variables
- **CORS Support**: Cross-origin resource sharing enabled
- **API Documentation**: Auto-generated OpenAPI/Swagger documentation
- **Health Checks**: Built-in health check endpoints
- **Statistics**: Todo completion statistics endpoint

## Project Structure

```
├── main.py              # FastAPI application entry point
├── database.py          # MongoDB connection and configuration
├── models.py            # Pydantic models for data validation
├── crud.py              # Database operations (CRUD)
├── requirements.txt     # Python dependencies
├── package.json         # Project scripts and metadata
├── .env.example         # Environment variables template
└── README.md           # This file
```

## Setup

### 1. Install Dependencies

```bash
# Install Python dependencies
npm run install
# or
pip install -r requirements.txt
```

### 2. Environment Configuration

Copy `.env.example` to `.env` and configure your settings:

```bash
cp .env.example .env
```

Edit `.env` with your MongoDB connection details:

```env
MONGODB_URL=mongodb://localhost:27017
DATABASE_NAME=todo_app
API_HOST=0.0.0.0
API_PORT=8000
DEBUG=True
```

### 3. Start MongoDB

Make sure MongoDB is running on your system:

```bash
# Using MongoDB Community Edition
mongod

# Or using Docker
docker run -d -p 27017:27017 --name mongodb mongo:latest
```

### 4. Run the Application

```bash
# Development mode (with auto-reload)
npm run dev

# Production mode
npm run start

# Or directly with uvicorn
uvicorn main:app --reload
```

The API will be available at `http://localhost:8000`

## API Documentation

Once the server is running, you can access:

- **Interactive API docs (Swagger UI)**: http://localhost:8000/docs
- **Alternative API docs (ReDoc)**: http://localhost:8000/redoc
- **OpenAPI JSON**: http://localhost:8000/openapi.json

## API Endpoints

### Health Check
- `GET /` - Basic health check
- `GET /health` - Detailed health check

### Todos
- `POST /todos` - Create a new todo
- `GET /todos` - Get all todos (with filtering and pagination)
- `GET /todos/{todo_id}` - Get a specific todo
- `PUT /todos/{todo_id}` - Update a todo
- `DELETE /todos/{todo_id}` - Delete a todo

### Statistics
- `GET /todos/stats/count` - Get todo statistics

## Example Usage

### Create a Todo

```bash
curl -X POST "http://localhost:8000/todos" \
     -H "Content-Type: application/json" \
     -d '{
       "title": "Learn FastAPI",
       "description": "Complete the FastAPI tutorial",
       "priority": "high",
       "tags": ["learning", "python"]
     }'
```

### Get All Todos

```bash
curl "http://localhost:8000/todos"
```

### Get Todos with Filtering

```bash
# Get only completed todos
curl "http://localhost:8000/todos?completed=true"

# Get high priority todos
curl "http://localhost:8000/todos?priority=high"

# Pagination
curl "http://localhost:8000/todos?skip=0&limit=10"
```

## Development

### Available Scripts

```bash
npm run dev          # Start development server with auto-reload
npm run start        # Start production server
npm run test         # Run tests
npm run lint         # Run code linting
npm run format       # Format code with Black
npm run install      # Install Python dependencies
```

### Testing

```bash
# Install test dependencies (included in requirements.txt)
pip install pytest pytest-asyncio httpx

# Run tests
npm run test
```

### Code Quality

```bash
# Format code
npm run format

# Lint code
npm run lint
```

## Docker Support

Build and run with Docker:

```bash
# Build Docker image
npm run docker:build

# Run Docker container
npm run docker:run
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `MONGODB_URL` | MongoDB connection string | `mongodb://localhost:27017` |
| `DATABASE_NAME` | Database name | `todo_app` |
| `API_HOST` | API host | `0.0.0.0` |
| `API_PORT` | API port | `8000` |
| `DEBUG` | Enable debug mode | `True` |
| `CORS_ORIGINS` | Comma-separated allowed CORS origins | `http://localhost:3000,http://127.0.0.1:3000` |
| `CORS_ALLOW_CREDENTIALS` | Allow credentials in CORS requests (forced `false` if `CORS_ORIGINS` includes `*`) | `true` |

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## License

MIT License
