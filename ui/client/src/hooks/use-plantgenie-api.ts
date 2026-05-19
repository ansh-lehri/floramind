/**
 * React hooks for PlantGenie API integration
 */

import { useState, useCallback, useEffect, useRef } from 'react';
import {
  authApi,
  conversationsApi,
  uploadsApi,
  createStreamConnection,
  UserInfo,
  UsageInfo,
  ConversationSummary,
  MessageAcceptedResponse,
  StreamEvent,
  ApiError,
} from '@/lib/api';

// Hook for user authentication state
export function useAuth() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [usage, setUsage] = useState<UsageInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchAuth = useCallback(async () => {
    try {
      setLoading(true);
      const [userInfo, usageInfo] = await Promise.all([
        authApi.getMe(),
        authApi.getUsage(),
      ]);
      setUser(userInfo);
      setUsage(usageInfo);
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        // Not logged in - that's ok for anonymous users
        setUser(null);
      } else {
        setError(e instanceof Error ? e.message : 'Failed to fetch auth');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAuth();
  }, [fetchAuth]);

  return { user, usage, loading, error, refetch: fetchAuth };
}

// Hook for managing conversations
export function useConversations() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchConversations = useCallback(async () => {
    try {
      setLoading(true);
      const data = await conversationsApi.list();
      setConversations(data.items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to fetch conversations');
    } finally {
      setLoading(false);
    }
  }, []);

  const createConversation = useCallback(async (title?: string) => {
    try {
      const conversation = await conversationsApi.create(title);
      setConversations((prev) => [conversation, ...prev]);
      return conversation;
    } catch (e) {
      throw e;
    }
  }, []);

  const deleteConversation = useCallback(async (id: string) => {
    try {
      await conversationsApi.delete(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
    } catch (e) {
      throw e;
    }
  }, []);

  return {
    conversations,
    loading,
    error,
    fetchConversations,
    createConversation,
    deleteConversation,
  };
}

// Hook for chat with streaming
export function useChat(conversationId: string | null) {
  const [messages, setMessages] = useState<Array<{
    id: string;
    role: 'user' | 'assistant' | 'system';
    content: string;
    attachments?: Array<{ id: string; url: string; thumbnail_url?: string }>;
    isStreaming?: boolean;
  }>>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingContent, setStreamingContent] = useState('');
  const [error, setError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const currentMessageIdRef = useRef<string | null>(null);

  // Fetch existing messages when conversation changes
  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      return;
    }

    const fetchMessages = async () => {
      try {
        const data = await conversationsApi.get(conversationId);
        setMessages(
          data.messages.map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content || '',
            attachments: m.attachments.map((a) => ({
              id: a.id,
              url: a.url,
              thumbnail_url: a.thumbnail_url || undefined,
            })),
          }))
        );
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed to fetch messages');
      }
    };

    fetchMessages();
  }, [conversationId]);

  // Handle streaming events
  const handleStreamEvent = useCallback((event: StreamEvent) => {
    switch (event.type) {
      case 'thinking':
        // Show thinking indicator
        setStreamingContent(`${event.data.content || 'Thinking...'}`);
        break;

      case 'tool_call':
        setStreamingContent(`Using ${event.data.tool}...`);
        break;

      case 'tool_result':
        // Tool completed
        break;

      case 'token':
        // Append token to streaming content
        setStreamingContent((prev) => {
          // If this is the first token after thinking, clear the thinking text
          if (prev.includes('Thinking') || prev.includes('Using')) {
            return String(event.data.content || '');
          }
          return prev + String(event.data.content || '');
        });
        break;

      case 'complete':
        // Finalize the message
        setIsStreaming(false);
        setMessages((prev) => {
          const updated = [...prev];
          const idx = updated.findIndex((m) => m.id === currentMessageIdRef.current);
          if (idx !== -1) {
            updated[idx] = {
              ...updated[idx],
              content: String(event.data.content || ''),
              isStreaming: false,
            };
          }
          return updated;
        });
        setStreamingContent('');
        currentMessageIdRef.current = null;
        break;

      case 'error':
        setError(String(event.data.message || 'An error occurred'));
        setIsStreaming(false);
        setStreamingContent('');
        break;
    }
  }, []);

  // Send a message
  const sendMessage = useCallback(
    async (content: string, attachmentIds?: string[]) => {
      if (!conversationId) {
        setError('No conversation selected');
        return;
      }

      try {
        setError(null);

        // Add user message locally
        const userMsgId = `user-${Date.now()}`;
        setMessages((prev) => [
          ...prev,
          {
            id: userMsgId,
            role: 'user',
            content,
          },
        ]);

        // Send to backend
        const attachments = attachmentIds?.map((id) => ({ upload_id: id }));
        const response = await conversationsApi.sendMessage(
          conversationId,
          content,
          attachments
        );

        // Add placeholder for assistant message
        currentMessageIdRef.current = response.message_id;
        setMessages((prev) => [
          ...prev,
          {
            id: response.message_id,
            role: 'assistant',
            content: '',
            isStreaming: true,
          },
        ]);

        // Connect to WebSocket for streaming
        setIsStreaming(true);
        wsRef.current = createStreamConnection(
          conversationId,
          handleStreamEvent,
          () => setError('Connection error'),
          () => setIsStreaming(false)
        );
      } catch (e) {
        if (e instanceof ApiError) {
          setError(e.message);
        } else {
          setError(e instanceof Error ? e.message : 'Failed to send message');
        }
      }
    },
    [conversationId, handleStreamEvent]
  );

  // Cleanup WebSocket on unmount
  useEffect(() => {
    return () => {
      wsRef.current?.close();
    };
  }, []);

  return {
    messages,
    isStreaming,
    streamingContent,
    error,
    sendMessage,
    setError,
  };
}

// Hook for file uploads
export function useUpload() {
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const upload = useCallback(async (file: File) => {
    try {
      setUploading(true);
      setError(null);
      const result = await uploadsApi.upload(file);
      return result;
    } catch (e) {
      const message = e instanceof Error ? e.message : 'Upload failed';
      setError(message);
      throw e;
    } finally {
      setUploading(false);
    }
  }, []);

  return { upload, uploading, error };
}
