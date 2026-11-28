import axios from 'axios';
import { Todo, TodoCreate, TodoUpdate, TodoStats } from '@/types/todo';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

export const todoApi = {
  // Get all todos with optional filtering
  getTodos: async (
    params?: {
      skip?: number;
      limit?: number;
      completed?: boolean;
      priority?: string;
    },
    signal?: AbortSignal
  ): Promise<Todo[]> => {
    const response = await api.get('/todos', { params, signal });
    return response.data;
  },

  // Get a specific todo by ID
  getTodo: async (id: string): Promise<Todo> => {
    const response = await api.get(`/todos/${id}`);
    return response.data;
  },

  // Create a new todo
  createTodo: async (todo: TodoCreate): Promise<Todo> => {
    const response = await api.post('/todos', todo);
    return response.data;
  },

  // Update a todo
  updateTodo: async (id: string, todo: TodoUpdate): Promise<Todo> => {
    const response = await api.put(`/todos/${id}`, todo);
    return response.data;
  },

  // Delete a todo
  deleteTodo: async (id: string): Promise<void> => {
    await api.delete(`/todos/${id}`);
  },

  // Get todo statistics
  getStats: async (): Promise<TodoStats> => {
    const response = await api.get('/todos/stats/count');
    return response.data;
  },

  // Health check
  healthCheck: async (): Promise<{ status: string; database: string; api: string }> => {
    const response = await api.get('/health');
    return response.data;
  },
};

export default api;
