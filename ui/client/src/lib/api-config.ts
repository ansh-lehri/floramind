/**
 * API Configuration for PlantGenie Frontend
 * Connects to the FastAPI backend
 */

// Backend API base URL
const env = (import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env;
export const API_BASE_URL = env?.VITE_API_BASE_URL || "http://localhost:8000";
export const IS_DEMO_MODE = env?.VITE_DEMO_MODE === "true" || !env?.VITE_API_BASE_URL;

// API endpoints
export const API_ENDPOINTS = {
  // Auth
  auth: {
    me: `${API_BASE_URL}/api/v1/auth/me`,
    usage: `${API_BASE_URL}/api/v1/auth/usage`,
    login: `${API_BASE_URL}/api/v1/auth/login`,
    register: `${API_BASE_URL}/api/v1/auth/register`,
    refresh: `${API_BASE_URL}/api/v1/auth/refresh`,
    google: `${API_BASE_URL}/api/v1/auth/google`,
    logout: `${API_BASE_URL}/api/v1/auth/logout`,
  },
  // Conversations
  conversations: {
    list: `${API_BASE_URL}/api/v1/conversations`,
    create: `${API_BASE_URL}/api/v1/conversations`,
    get: (id: string) => `${API_BASE_URL}/api/v1/conversations/${id}`,
    update: (id: string) => `${API_BASE_URL}/api/v1/conversations/${id}`,
    delete: (id: string) => `${API_BASE_URL}/api/v1/conversations/${id}`,
    messages: (id: string) => `${API_BASE_URL}/api/v1/conversations/${id}/messages`,
  },
  // Uploads
  uploads: {
    create: `${API_BASE_URL}/api/v1/uploads`,
    get: (id: string) => `${API_BASE_URL}/api/v1/uploads/${id}`,
  },
  // Plants catalog
  plants: {
    list: `${API_BASE_URL}/api/v1/plants`,
    get: (id: string) => `${API_BASE_URL}/api/v1/plants/${id}`,
  },
} as const;

// WebSocket URL for streaming (legacy - connects to FastAPI backend)
export const getStreamUrl = (conversationId: string): string => {
  const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = new URL(API_BASE_URL).host;
  return `${wsProtocol}//${host}/ws/stream/${conversationId}`;
};

// SSE URL for streaming (connects to Express server on same origin)
export const getSSEUrl = (conversationId: string): string => {
  // SSE endpoint is served by the Express server (same origin as the app)
  return `${window.location.origin}/api/stream/${conversationId}`;
};

export const getBackendSSEUrl = (conversationId: string): string => {
  return `${API_BASE_URL}/api/v1/stream/${conversationId}/sse`;
};
