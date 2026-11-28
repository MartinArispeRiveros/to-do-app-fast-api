'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import axios from 'axios';
import { Todo, TodoCreate, TodoUpdate, TodoStats } from '@/types/todo';
import { todoApi } from '@/lib/api';
import { TodoItem } from '@/components/TodoItem';
import { TodoForm } from '@/components/TodoForm';
import { TodoStatsComponent } from '@/components/TodoStats';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Plus, RefreshCw, AlertCircle } from 'lucide-react';

const PAGE_SIZE = 100;

export default function Home() {
  const [todos, setTodos] = useState<Todo[]>([]);
  const [stats, setStats] = useState<TodoStats>({ total: 0, completed: 0, pending: 0, completion_rate: 0 });
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingTodo, setEditingTodo] = useState<Todo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [filter, setFilter] = useState<'all' | 'pending' | 'completed'>('all');

  const requestIdRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  const loadStats = useCallback(async () => {
    try {
      const data = await todoApi.getStats();
      setStats(data);
    } catch (err) {
      console.error('Error loading stats:', err);
    }
  }, []);

  const loadTodos = useCallback(async (skip = 0, append = false) => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const currentRequestId = ++requestIdRef.current;

    if (append) {
      setIsLoadingMore(true);
    } else {
      setIsLoading(true);
    }

    try {
      setError(null);
      const params = {
        skip,
        limit: PAGE_SIZE,
        ...(filter === 'all' ? {} : { completed: filter === 'completed' }),
      };
      const data = await todoApi.getTodos(params, controller.signal);
      if (currentRequestId !== requestIdRef.current) return;

      if (append) {
        setTodos((prev) => {
          const seen = new Set(prev.map((todo) => todo.id));
          return [...prev, ...data.filter((todo) => !seen.has(todo.id))];
        });
      } else {
        setTodos(data);
      }
      setHasMore(data.length === PAGE_SIZE);
    } catch (err) {
      if (axios.isCancel(err) || (err instanceof Error && err.name === 'CanceledError')) {
        return;
      }
      if (currentRequestId !== requestIdRef.current) return;
      setError('Failed to load todos. Please check if the API is running.');
      console.error('Error loading todos:', err);
    } finally {
      if (currentRequestId === requestIdRef.current) {
        setIsLoading(false);
        setIsLoadingMore(false);
      }
    }
  }, [filter]);

  useEffect(() => {
    loadTodos(0, false);
    loadStats();
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [loadTodos, loadStats]);

  const handleRefresh = async () => {
    await Promise.all([loadTodos(0, false), loadStats()]);
  };

  const handleLoadMore = async () => {
    if (isLoadingMore || !hasMore) return;
    await loadTodos(todos.length, true);
  };

  const handleCreateTodo = async (data: TodoCreate) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setFormError(null);
    try {
      setError(null);
      const newTodo = await todoApi.createTodo(data);
      setTodos((prev) => [newTodo, ...prev]);
      setIsFormOpen(false);
      await loadStats();
    } catch (err) {
      setFormError('Failed to create todo. Please check your input and try again.');
      console.error('Error creating todo:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleUpdateTodo = async (data: TodoUpdate) => {
    if (!editingTodo || isSubmitting) return;
    const targetId = editingTodo.id;
    setIsSubmitting(true);
    setFormError(null);
    try {
      setError(null);
      const updatedTodo = await todoApi.updateTodo(targetId, data);
      setTodos((prev) => prev.map((todo) => (todo.id === targetId ? updatedTodo : todo)));
      setEditingTodo(null);
      await loadStats();
    } catch (err) {
      setFormError('Failed to update todo. Please check your input and try again.');
      console.error('Error updating todo:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleTodo = async (id: string, completed: boolean) => {
    try {
      setError(null);
      const updatedTodo = await todoApi.updateTodo(id, { completed });
      setTodos((prev) => prev.map((todo) => (todo.id === id ? updatedTodo : todo)));
      await loadStats();
    } catch (err) {
      setError('Failed to update todo');
      console.error('Error toggling todo:', err);
    }
  };

  const handleDeleteTodo = async (id: string) => {
    if (!confirm('Are you sure you want to delete this todo?')) return;
    
    try {
      setError(null);
      await todoApi.deleteTodo(id);
      setTodos((prev) => prev.filter((todo) => todo.id !== id));
      await loadStats();
    } catch (err) {
      setError('Failed to delete todo');
      console.error('Error deleting todo:', err);
    }
  };

  const filteredTodos = todos.filter(todo => {
    if (filter === 'completed') return todo.completed;
    if (filter === 'pending') return !todo.completed;
    return true;
  });

  return (
    <div className="container mx-auto px-4 py-8 max-w-4xl">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-3xl font-bold">Todo App</h1>
          <p className="text-muted-foreground">Manage your tasks efficiently</p>
        </div>
        <div className="flex space-x-2">
          <Button onClick={handleRefresh} variant="outline" size="icon" disabled={isLoading}>
            <RefreshCw className="h-4 w-4" />
          </Button>
          <Dialog
            open={isFormOpen}
            onOpenChange={(open) => {
              setIsFormOpen(open);
              setFormError(null);
            }}
          >
            <DialogTrigger asChild>
              <Button>
                <Plus className="h-4 w-4 mr-2" />
                Add Todo
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create New Todo</DialogTitle>
              </DialogHeader>
              <TodoForm
                onSubmit={handleCreateTodo}
                onCancel={() => {
                  setIsFormOpen(false);
                  setFormError(null);
                }}
                isLoading={isSubmitting}
                error={formError}
              />
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {error && (
        <Card className="mb-6 border-destructive">
          <CardContent className="p-4">
            <div className="flex items-center space-x-2 text-destructive">
              <AlertCircle className="h-4 w-4" />
              <span>{error}</span>
            </div>
          </CardContent>
        </Card>
      )}

      <TodoStatsComponent stats={stats} />

      <div className="flex space-x-2 mb-6">
        <Button
          variant={filter === 'all' ? 'default' : 'outline'}
          onClick={() => setFilter('all')}
        >
          All ({stats.total})
        </Button>
        <Button
          variant={filter === 'pending' ? 'default' : 'outline'}
          onClick={() => setFilter('pending')}
        >
          Pending ({stats.pending})
        </Button>
        <Button
          variant={filter === 'completed' ? 'default' : 'outline'}
          onClick={() => setFilter('completed')}
        >
          Completed ({stats.completed})
        </Button>
      </div>

      {isLoading ? (
        <div className="text-center py-8">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto"></div>
          <p className="mt-2 text-muted-foreground">Loading todos...</p>
        </div>
      ) : filteredTodos.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center">
            <p className="text-muted-foreground">
              {filter === 'all' ? 'No todos yet. Create your first one!' : 
               filter === 'pending' ? 'No pending todos. Great job!' : 
               'No completed todos yet.'}
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {filteredTodos.map((todo) => (
            <TodoItem
              key={todo.id}
              todo={todo}
              onToggle={handleToggleTodo}
              onDelete={handleDeleteTodo}
              onEdit={(selected) => {
                setFormError(null);
                setEditingTodo(selected);
              }}
            />
          ))}
          {hasMore && (
            <div className="text-center pt-2">
              <Button variant="outline" onClick={handleLoadMore} disabled={isLoadingMore}>
                {isLoadingMore ? 'Loading more...' : 'Load More'}
              </Button>
            </div>
          )}
        </div>
      )}

      {editingTodo && (
        <Dialog
          open={!!editingTodo}
          onOpenChange={(open) => {
            if (!open) {
              setEditingTodo(null);
              setFormError(null);
            }
          }}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Edit Todo</DialogTitle>
            </DialogHeader>
            <TodoForm
              todo={editingTodo}
              onSubmit={handleUpdateTodo}
              onCancel={() => {
                setEditingTodo(null);
                setFormError(null);
              }}
              isLoading={isSubmitting}
              error={formError}
            />
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
