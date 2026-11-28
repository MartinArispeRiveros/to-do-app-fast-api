export interface Todo {
  id: string;
  title: string;
  description?: string | null;
  completed: boolean;
  priority: 'low' | 'medium' | 'high';
  due_date?: string | null;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface TodoCreate {
  title: string;
  description?: string | null;
  completed?: boolean;
  priority?: 'low' | 'medium' | 'high';
  due_date?: string | null;
  tags?: string[];
}

export interface TodoUpdate {
  title?: string;
  description?: string | null;
  completed?: boolean;
  priority?: 'low' | 'medium' | 'high';
  due_date?: string | null;
  tags?: string[];
}

export interface TodoStats {
  total: number;
  completed: number;
  pending: number;
  completion_rate: number;
}
