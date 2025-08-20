// MongoDB initialization script
// This script creates a user for the todo_app database

db = db.getSiblingDB('todo_app');

// Create a user for the todo_app database
db.createUser({
  user: 'todo_user',
  pwd: 'todo_password',
  roles: [
    {
      role: 'readWrite',
      db: 'todo_app'
    }
  ]
});

// Create an index on the todos collection for better performance
db.todos.createIndex({ "created_at": -1 });
db.todos.createIndex({ "completed": 1 });
db.todos.createIndex({ "priority": 1 });

print('Database initialized successfully!');
