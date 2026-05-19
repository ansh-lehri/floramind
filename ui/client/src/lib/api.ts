/**
 * API functions for PlantGenie Backend integration
 */

import { API_ENDPOINTS, getStreamUrl } from './api-config';

// Types matching backend schemas
export interface ConversationSummary {
  id: string;
  title: string | null;
  summary: string | null;
  thumbnail_url: string | null;
  message_count: number;
  last_message_at: string | null;
  created_at: string;
}

export interface MessageSummary {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string | null;
  attachments: AttachmentResponse[];
  created_at: string;
}

export interface AttachmentResponse {
  id: string;
  type: string;
  url: string;
  thumbnail_url: string | null;
}

export interface MessageAcceptedResponse {
  message_id: string;
  status: string;
  stream_url: string;
}

export interface UserInfo {
  id?: string;
  email?: string;
  name?: string | null;
  avatar_url?: string | null;
  tier?: string;
  is_anonymous?: boolean;
  auth_provider?: string;
}

export interface UsageInfo {
  chats_used: number;
  limit: number;
  remaining: number;
  reset_at?: string;
}

// Streaming event types from backend
export interface StreamEvent {
  type: 'thinking' | 'tool_call' | 'tool_result' | 'token' | 'error' | 'complete';
  message_id: string;
  data: Record<string, unknown>;
  sequence: number;
  timestamp: string;
}

// API Error handling
class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      data.error?.code || 'UNKNOWN_ERROR',
      data.error?.message || response.statusText
    );
  }

  // Handle 204 No Content
  if (response.status === 204) {
    return null as T;
  }

  return response.json();
}

// Auth API
export const authApi = {
  async getMe(): Promise<UserInfo> {
    const response = await fetch(API_ENDPOINTS.auth.me, {
      credentials: 'include',
    });
    return handleResponse(response);
  },

  async getUsage(): Promise<UsageInfo> {
    const response = await fetch(API_ENDPOINTS.auth.usage, {
      credentials: 'include',
    });
    return handleResponse(response);
  },

  getGoogleLoginUrl(): string {
    return API_ENDPOINTS.auth.google;
  },

  async logout(): Promise<{ message: string }> {
    const response = await fetch(API_ENDPOINTS.auth.logout, {
      method: "POST",
      credentials: "include",
    });
    return handleResponse(response);
  },
};

// Conversations API
export const conversationsApi = {
  async list(page = 1, limit = 20): Promise<{ items: ConversationSummary[]; total: number }> {
    const url = `${API_ENDPOINTS.conversations.list}?page=${page}&limit=${limit}`;
    const response = await fetch(url, {
      credentials: 'include',
    });
    return handleResponse(response);
  },

  async create(title?: string): Promise<ConversationSummary> {
    const response = await fetch(API_ENDPOINTS.conversations.create, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ title }),
    });
    return handleResponse(response);
  },

  async get(id: string): Promise<ConversationSummary & { messages: MessageSummary[] }> {
    const response = await fetch(API_ENDPOINTS.conversations.get(id), {
      credentials: 'include',
    });
    return handleResponse(response);
  },

  async delete(id: string): Promise<void> {
    const response = await fetch(API_ENDPOINTS.conversations.delete(id), {
      method: 'DELETE',
      credentials: 'include',
    });
    return handleResponse(response);
  },

  async sendMessage(
    conversationId: string,
    content: string,
    attachments?: { upload_id: string }[]
  ): Promise<MessageAcceptedResponse> {
    const response = await fetch(API_ENDPOINTS.conversations.messages(conversationId), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ content, attachments }),
    });
    return handleResponse(response);
  },
};

// Uploads API
export const uploadsApi = {
  async upload(file: File): Promise<{ id: string; url: string; thumbnail_url: string }> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(API_ENDPOINTS.uploads.create, {
      method: 'POST',
      credentials: 'include',
      body: formData,
    });
    return handleResponse(response);
  },
};

// WebSocket streaming connection
export function createStreamConnection(
  conversationId: string,
  onEvent: (event: StreamEvent) => void,
  onError?: (error: Event) => void,
  onClose?: () => void
): WebSocket {
  const url = getStreamUrl(conversationId);
  const ws = new WebSocket(url);

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data) as StreamEvent;
      onEvent(data);
    } catch (e) {
      console.error('Failed to parse WebSocket message:', e);
    }
  };

  ws.onerror = (error) => {
    console.error('WebSocket error:', error);
    onError?.(error);
  };

  ws.onclose = () => {
    onClose?.();
  };

  return ws;
}

export { ApiError };
