import { useState, useEffect, useRef, useCallback } from "react";
import { useDropzone } from "react-dropzone";
import { motion, AnimatePresence } from "framer-motion";
import { ScanLine, X, Upload, Sparkles, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Navbar } from "@/components/layout/Navbar";
import { ChatInterface } from "@/components/chat/ChatInterface";
import { PlantCard } from "@/components/plants/PlantCard";
import { PlantDetailPanel } from "@/components/plants/PlantDetailPanel";
import { MOCK_PLANTS, INITIAL_CHAT_MESSAGES, Message, Plant } from "@/lib/mock-data";
import demoRoomImg from "@assets/generated_images/modern_bright_living_room_with_empty_corners_ready_for_plants.png";
import { Badge } from "@/components/ui/badge";
import {
  conversationsApi,
  uploadsApi,
  authApi,
  StreamEvent,
  ApiError
} from "@/lib/api";
import { useStreamingChat } from "@/hooks/use-streaming-chat";
import { getBackendSSEUrl, IS_DEMO_MODE } from "@/lib/api-config";

// Extend Message type to include session ID
interface ExtendedMessage extends Message {
  sessionId?: string;
  isStreaming?: boolean;
}

interface Session {
  id: string;
  image: string;
  recommendations: Plant[];
  timestamp: number;
  conversationId?: string;
}

const DEFAULT_FOLLOW_UP_SUGGESTIONS = [
  "Only pet-safe plants",
  "Something with flowers?",
  "Replace one plant",
  "Show placement preview",
];

export default function Home() {
  const [messages, setMessages] = useState<ExtendedMessage[]>(INITIAL_CHAT_MESSAGES);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [streamingContent, setStreamingContent] = useState<string>("");
  const [pendingImage, setPendingImage] = useState<{ file: File; preview: string } | null>(null);
  const [isRateLimited, setIsRateLimited] = useState(false);
  const [showMobileChat, setShowMobileChat] = useState(false);
  const [hasNewMessage, setHasNewMessage] = useState(false);
  const [selectedPlant, setSelectedPlant] = useState<Plant | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const fallbackTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const responseReceivedRef = useRef<boolean>(false);

  // SSE Streaming hook
  const {
    startStreaming: startSSEStreaming,
    stopStreaming: stopSSEStreaming,
    phase: streamingPhase,
    thinkingContent,
    accumulatedTokens,
    finalContent: sseFinalContent,
    recommendations: sseRecommendations,
    error: sseError,
    isStreaming: isSSEStreaming,
    floramindEvent,
  } = useStreamingChat();

  // Helper to check if error is a rate limit error
  const isRateLimitError = (e: unknown): boolean => {
    if (e instanceof ApiError) {
      return e.status === 429 || e.code === 'RATE_LIMITED' || e.code === 'CHAT_LIMIT_REACHED';
    }
    return false;
  };

  // Helper to add system message to chat
  const addSystemMessage = (content: string, sessionId?: string) => {
    const msg: ExtendedMessage = {
      id: Date.now().toString(),
      role: "system",
      content,
      type: "text",
      sessionId
    };
    setMessages(prev => [...prev, msg]);
  };

  const activeSession = sessions.find(s => s.id === activeSessionId);

  const hydrateRecommendationImages = useCallback((plants: Plant[]) => {
    return plants.map((plant) => {
      const localMatch =
        MOCK_PLANTS.find((p) => p.id === plant.id) ||
        MOCK_PLANTS.find((p) => p.name.toLowerCase() === plant.name.toLowerCase()) ||
        MOCK_PLANTS.find((p) => p.scientificName.toLowerCase() === plant.scientificName.toLowerCase());
      return localMatch ? { ...plant, image: localMatch.image } : plant;
    });
  }, []);

  const setFallbackTimeout = useCallback((sessionId: string | undefined, timeoutMs: number, isRecommendation: boolean) => {
    if (fallbackTimeoutRef.current) {
      clearTimeout(fallbackTimeoutRef.current);
    }

    fallbackTimeoutRef.current = setTimeout(() => {
      if (responseReceivedRef.current) return;

      if (isRecommendation && sessionId) {
        setSessions((prev) =>
          prev.map((s) => (s.id === sessionId ? { ...s, recommendations: MOCK_PLANTS } : s))
        );
      }

      setMessages((prev) => {
        const filtered = prev.filter((m) => !m.isStreaming);
        const fallbackRecommendationMsg: ExtendedMessage = {
          id: (Date.now() + 1).toString(),
          role: "system",
          content: "I've analyzed your space! Here are my top recommendations for plants that would thrive here.",
          type: "recommendation",
          recommendations: MOCK_PLANTS,
          sessionId,
          followUpSuggestions: DEFAULT_FOLLOW_UP_SUGGESTIONS,
        };

        const responses = [
          "For that corner near the window, a Monstera would thrive — it loves bright indirect light. Would you like to see a placement preview?",
          "Based on the light analysis, I'd recommend a Snake Plant for that darker area by the door. Nearly indestructible and great for air quality.",
          "If you have pets, I should mention that the Fiddle Leaf Fig is toxic to cats and dogs. Want me to filter for pet-safe options only?",
          "The Spider Plant would look great trailing from that shelf. It's one of the easiest plants to care for and completely non-toxic.",
        ];

        const fallbackTextMsg: ExtendedMessage = {
          id: (Date.now() + 1).toString(),
          role: "system",
          content: responses[Math.floor(Math.random() * responses.length)],
          type: "text",
          sessionId,
          followUpSuggestions: DEFAULT_FOLLOW_UP_SUGGESTIONS,
        };

        return [...filtered, isRecommendation ? fallbackRecommendationMsg : fallbackTextMsg];
      });

      setIsAnalyzing(false);
    }, timeoutMs);
  }, []);

  // Initialize: fetch auth status to set up anonymous session cookie
  useEffect(() => {
    const initAuth = async () => {
      try {
        await authApi.getMe();
      } catch (e) {
        // Anonymous user - cookie will be set automatically
        console.log("Anonymous session initialized");
      }
    };
    initAuth();
  }, []);

  // Cleanup WebSocket on unmount
  useEffect(() => {
    return () => {
      wsRef.current?.close();
    };
  }, []);

  // Show notification dot when AI is analyzing (for mobile)
  useEffect(() => {
    if (isAnalyzing || isSSEStreaming) {
      setHasNewMessage(true);
    }
  }, [isAnalyzing, isSSEStreaming]);

  // Handle SSE streaming completion
  useEffect(() => {
    if (streamingPhase === "complete" && sseFinalContent) {
      setIsAnalyzing(false);
      responseReceivedRef.current = true;

      // Clear any fallback timeout
      if (fallbackTimeoutRef.current) {
        clearTimeout(fallbackTimeoutRef.current);
        fallbackTimeoutRef.current = null;
      }

      const hydratedRecommendations = hydrateRecommendationImages(
        sseRecommendations.length > 0 ? sseRecommendations : MOCK_PLANTS
      );

      // Finalize the assistant message
      setMessages((prev) => {
        const updated = [...prev];
        const lastIdx = updated.length - 1;
        if (lastIdx >= 0 && updated[lastIdx].isStreaming) {
          const baseMessage: ExtendedMessage = {
            ...updated[lastIdx],
            content: sseFinalContent,
            isStreaming: false,
          };

          if (floramindEvent?.type === "zone_selection") {
            updated[lastIdx] = {
              ...baseMessage,
              type: "zone_selection",
              zones: floramindEvent.zones,
            };
          } else if (floramindEvent?.type === "pending_zone_chips") {
            updated[lastIdx] = {
              ...baseMessage,
              type: sseRecommendations.length > 0 ? "recommendation" : "text",
              recommendations: hydratedRecommendations,
              pendingZones: floramindEvent.pendingZones || floramindEvent.zones,
            };
          } else if (floramindEvent?.type === "clarification") {
            updated[lastIdx] = {
              ...baseMessage,
              type: "clarification",
              clarificationOptions: floramindEvent.clarificationOptions,
            };
          } else if (floramindEvent?.type === "follow_up") {
            updated[lastIdx] = {
              ...baseMessage,
              type: sseRecommendations.length > 0 ? "recommendation" : "text",
              recommendations: hydratedRecommendations,
              followUpSuggestions: floramindEvent.followUpSuggestions || DEFAULT_FOLLOW_UP_SUGGESTIONS,
            };
          } else {
            updated[lastIdx] = {
              ...baseMessage,
              type: sseRecommendations.length > 0 ? "recommendation" : "text",
              recommendations: hydratedRecommendations,
              followUpSuggestions: sseRecommendations.length > 0 ? DEFAULT_FOLLOW_UP_SUGGESTIONS : undefined,
            };
          }
        }
        return updated;
      });

      // Update session with recommendations
      if (activeSessionId) {
        setSessions((prev) =>
          prev.map((s) =>
            s.id === activeSessionId
              ? { ...s, recommendations: hydratedRecommendations }
              : s
          )
        );
      }

      setStreamingContent("");
    }
  }, [streamingPhase, sseFinalContent, sseRecommendations, activeSessionId, floramindEvent, hydrateRecommendationImages]);

  // Handle SSE errors
  useEffect(() => {
    if (streamingPhase === "error" && sseError) {
      console.error("SSE Error:", sseError);
      setIsAnalyzing(false);

      // Show fallback response on error
      const currentSessionId = activeSessionId;
      setMessages((prev) => {
        const filtered = prev.filter((m) => !m.isStreaming);
        const aiMsg: ExtendedMessage = {
          id: (Date.now() + 1).toString(),
          role: "system",
          content: "I've analyzed your space! Here are my top recommendations for plants that would thrive here.",
          type: "recommendation",
          recommendations: MOCK_PLANTS,
          sessionId: currentSessionId || undefined,
          followUpSuggestions: DEFAULT_FOLLOW_UP_SUGGESTIONS,
        };
        return [...filtered, aiMsg];
      });

      if (currentSessionId) {
        setSessions((prev) =>
          prev.map((s) =>
            s.id === currentSessionId ? { ...s, recommendations: MOCK_PLANTS } : s
          )
        );
      }
    }
  }, [streamingPhase, sseError, activeSessionId]);

  // Handle streaming events from WebSocket
  const handleStreamEvent = useCallback((event: StreamEvent) => {
    console.log("Stream event:", event);

    switch (event.type) {
      case 'thinking':
        setStreamingContent(String(event.data.content || 'Thinking...'));
        break;

      case 'tool_call':
        setStreamingContent(`Using ${event.data.tool}...`);
        break;

      case 'token':
        setStreamingContent((prev) => {
          if (prev.includes('Thinking') || prev.includes('Using')) {
            return String(event.data.content || '');
          }
          return prev + String(event.data.content || '');
        });
        break;

      case 'complete':
        // Mark that we received a response
        responseReceivedRef.current = true;
        // Clear fallback timeout since we got a real response
        if (fallbackTimeoutRef.current) {
          clearTimeout(fallbackTimeoutRef.current);
          fallbackTimeoutRef.current = null;
        }
        setIsAnalyzing(false);
        const content = String(event.data.content || '');
        const recommendations = event.data.recommendations as Plant[] | undefined;

        // Finalize the assistant message
        setMessages((prev) => {
          const updated = [...prev];
          const lastIdx = updated.length - 1;
          if (lastIdx >= 0 && updated[lastIdx].isStreaming) {
            updated[lastIdx] = {
              ...updated[lastIdx],
              content: content,
              isStreaming: false,
              type: recommendations ? 'recommendation' : 'text',
              recommendations: recommendations || MOCK_PLANTS, // Use mock plants for demo
            };
          }
          return updated;
        });

        // Update session with recommendations
        if (recommendations || true) { // Always add recommendations for demo
          setSessions(prev => prev.map(s =>
            s.id === activeSessionId
              ? { ...s, recommendations: recommendations || MOCK_PLANTS }
              : s
          ));
        }

        setStreamingContent('');
        break;

      case 'error':
        setError(String(event.data.message || 'An error occurred'));
        setIsAnalyzing(false);
        setStreamingContent('');
        break;
    }
  }, [activeSessionId]);

  // Create or get conversation
  const ensureConversation = async (): Promise<string> => {
    if (currentConversationId) {
      return currentConversationId;
    }

    try {
      const conversation = await conversationsApi.create("Plant Design Session");
      setCurrentConversationId(conversation.id);
      return conversation.id;
    } catch (e) {
      if (e instanceof ApiError) {
        throw new Error(e.message);
      }
      throw e;
    }
  };

  // Drag and Drop for the main area
  const onDrop = (acceptedFiles: File[]) => {
    if (acceptedFiles.length > 0) {
      handleFileUpload(acceptedFiles[0]);
    }
  };

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'image/*': [] },
    multiple: false,
    noClick: true
  });

  // Stage file for upload - don't process immediately
  const handleFileUpload = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      const imgSrc = reader.result as string;
      setPendingImage({ file, preview: imgSrc });
    };
    reader.readAsDataURL(file);
  };

  // Clear pending image
  const clearPendingImage = () => {
    setPendingImage(null);
  };

  const createNewSession = async (imgSrc: string, messageContent: string, file?: File) => {
    const newSessionId = Date.now().toString();
    setError(null);
    responseReceivedRef.current = false; // Reset for new request

    // 1. Add user message with image
    const userMsg: ExtendedMessage = {
      id: Date.now().toString(),
      role: "user",
      content: messageContent,
      type: "image",
      attachmentUrl: imgSrc,
      sessionId: newSessionId
    };

    setMessages(prev => [...prev, userMsg]);
    setIsAnalyzing(true);

    // 2. Create placeholder session
    const newSession: Session = {
      id: newSessionId,
      image: imgSrc,
      recommendations: [],
      timestamp: Date.now()
    };

    setSessions(prev => [...prev, newSession]);
    setActiveSessionId(newSessionId);

    // Add placeholder assistant message
    const aiMsgId = `msg_${Date.now()}`;
    setMessages(prev => [...prev, {
      id: aiMsgId,
      role: "system",
      content: "",
      type: "text",
      sessionId: newSessionId,
      isStreaming: true,
    }]);

    if (IS_DEMO_MODE) {
      const isZonePrompt = /living room.*office|office.*living room|multiple zones/i.test(messageContent);
      const demoConversationId = `${isZonePrompt ? "zone_demo" : "demo"}_${Date.now()}`;
      startSSEStreaming(demoConversationId);
      setFallbackTimeout(newSessionId, 20000, true);
      return;
    }

    try {
      const conversationId = await ensureConversation();
      let attachments: { upload_id: string }[] | undefined;

      if (file) {
        const uploadResult = await uploadsApi.upload(file);
        attachments = [{ upload_id: uploadResult.id }];
        setSessions((prev) =>
          prev.map((s) =>
            s.id === newSessionId
              ? { ...s, conversationId, image: uploadResult.url || imgSrc }
              : s
          )
        );
      }

      await conversationsApi.sendMessage(conversationId, messageContent, attachments);
      startSSEStreaming(conversationId, getBackendSSEUrl(conversationId));
      setFallbackTimeout(newSessionId, 60000, true);
    } catch (e) {
      if (isRateLimitError(e)) {
        setIsRateLimited(true);
        setError("Chat limit reached. Sign up for more.");
        setIsAnalyzing(false);
        return;
      }

      const demoConversationId = `demo_${Date.now()}`;
      startSSEStreaming(demoConversationId);
      setFallbackTimeout(newSessionId, 20000, true);
    }
  };

  const handleSendMessage = async (text: string) => {
    setError(null);
    responseReceivedRef.current = false; // Reset for new request

    // If there's a pending image, create a new session with it
    if (pendingImage) {
      const messageContent = text.trim() || "Can you recommend plants for this space?";
      await createNewSession(pendingImage.preview, messageContent, pendingImage.file);
      setPendingImage(null);
      return;
    }

    // Add user message (text only)
    const userMsg: ExtendedMessage = {
      id: Date.now().toString(),
      role: "user",
      content: text,
      type: "text",
      sessionId: activeSessionId || undefined
    };
    setMessages(prev => [...prev, userMsg]);

    // Add placeholder for assistant response
    setMessages(prev => [...prev, {
      id: `msg_${Date.now()}`,
      role: "system",
      content: "",
      type: "text",
      sessionId: activeSessionId || undefined,
      isStreaming: true,
    }]);

    setIsAnalyzing(true);

    if (IS_DEMO_MODE) {
      const isZonePrompt = /living room.*office|office.*living room|multiple zones/i.test(text);
      const demoConversationId = `${isZonePrompt ? "zone_demo" : "demo"}_${Date.now()}`;
      startSSEStreaming(demoConversationId);
      setFallbackTimeout(activeSessionId || undefined, 20000, false);
      return;
    }

    try {
      const conversationId = await ensureConversation();
      await conversationsApi.sendMessage(conversationId, text);
      startSSEStreaming(conversationId, getBackendSSEUrl(conversationId));
      setFallbackTimeout(activeSessionId || undefined, 60000, false);
    } catch (e) {
      if (isRateLimitError(e)) {
        setIsRateLimited(true);
        setError("Chat limit reached. Sign up for more.");
        setIsAnalyzing(false);
        return;
      }
      const demoConversationId = `demo_${Date.now()}`;
      startSSEStreaming(demoConversationId);
      setFallbackTimeout(activeSessionId || undefined, 20000, false);
    }
  };

  const useDemo = () => {
    createNewSession(demoRoomImg, "Can you recommend plants for this space?");
    setTimeout(() => {
      setMessages((prev) => [
        ...prev,
        {
          id: `followup_${Date.now()}`,
          role: "system",
          content: "These plants are well-suited to your living room conditions. Want me to help with another space?",
          type: "text",
          sessionId: activeSessionId || undefined,
          followUpSuggestions: [
            "Show me pet-safe only",
            "I want low-maintenance plants",
            "Try a different style",
          ],
        },
      ]);
    }, 5000);
  };

  const handleSessionSelect = (sessionId: string | undefined) => {
    if (sessionId) {
      setActiveSessionId(sessionId);
    }
  };

  return (
    <div className="h-screen bg-background flex flex-col overflow-hidden selection:bg-primary/20">
      <Navbar />

      {/* Error Banner */}
      {error && (
        <div className="bg-destructive/10 border-b border-destructive/20 px-4 py-2 flex items-center justify-between">
          <div className="flex items-center gap-2 text-destructive text-sm">
            <AlertCircle className="w-4 h-4" />
            {error}
          </div>
          <Button variant="ghost" size="sm" onClick={() => setError(null)}>
            <X className="w-4 h-4" />
          </Button>
        </div>
      )}

      {/* Mobile Tab Bar — only visible on mobile */}
      <div className="md:hidden flex border-b border-border bg-background shrink-0">
        <button
          className={`flex-1 flex items-center justify-center gap-2 py-3 text-sm font-medium transition-colors border-b-2 ${
            !showMobileChat
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground"
          }`}
          onClick={() => setShowMobileChat(false)}
        >
          <svg width="16" height="16" viewBox="0 0 30 30" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M15 4C10 4 7 8 7 13C7 17 9 20 12 21L12 17C10 16 9 14 9 12C9 9 11 7 14 7L14 4Z" fill="currentColor"/>
            <path d="M15 4C20 4 23 8 23 13C23 17 21 20 18 21L18 17C20 16 21 14 21 12C21 9 19 7 16 7L16 4Z" fill="currentColor"/>
            <rect x="14" y="20" width="2" height="6" rx="1" fill="currentColor"/>
            <ellipse cx="11.5" cy="14" rx="1.5" ry="2" fill={!showMobileChat ? "#2D6A4F" : "transparent"}/>
            <ellipse cx="18.5" cy="14" rx="1.5" ry="2" fill={!showMobileChat ? "#2D6A4F" : "transparent"}/>
          </svg>
          My Space
        </button>
        <button
          className={`flex-1 flex items-center justify-center gap-2 py-3 text-sm font-medium transition-colors border-b-2 relative ${
            showMobileChat
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground"
          }`}
          onClick={() => { setShowMobileChat(true); setHasNewMessage(false); }}
        >
          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
          Chat
          {hasNewMessage && !showMobileChat && (
            <span className="absolute top-2 right-6 w-2 h-2 bg-red-500 rounded-full animate-pulse" />
          )}
        </button>
      </div>

      <main className="flex-1 container mx-auto px-3 sm:px-4 md:px-6 py-4 sm:py-6 flex flex-col md:grid md:grid-cols-12 gap-3 sm:gap-4 md:gap-6 overflow-hidden h-full pb-4 sm:pb-6">

          {/* Left Column: Visualizer (Spotlight) - Hidden on mobile when chat tab is active */}
          <div className={`md:col-span-7 lg:col-span-8 flex flex-col gap-3 sm:gap-4 h-full overflow-y-auto ${showMobileChat ? "hidden md:flex" : "flex"}`}>
          <div className="space-y-1 sm:space-y-2 shrink-0">
            <h1 className="text-2xl sm:text-3xl font-serif font-bold text-foreground">
              Your Green <span className="text-primary italic">Space</span>
            </h1>
            <p className="text-sm sm:text-base text-muted-foreground dark:text-foreground/90">
              Share a photo of your space — Flora will find the right plants for it.
            </p>
          </div>

          <div
            {...getRootProps()}
            className={`
              flex-1 rounded-2xl sm:rounded-3xl border border-border overflow-hidden relative min-h-[280px] sm:min-h-[350px] md:min-h-[400px] flex flex-col transition-all duration-300
              ${isDragActive ? 'border-primary ring-2 ring-primary/20 bg-primary/5' : 'bg-secondary/20'}
            `}
          >
            <input {...getInputProps()} />

            <AnimatePresence mode="wait">
              {activeSession ? (
                <motion.div
                  key={activeSession.id}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  className="relative w-full h-full flex flex-col"
                >
                  {/* Image Area - Slightly reduced to give more space to chat */}
                  <div className="relative flex-grow min-h-[160px] sm:min-h-[220px] md:min-h-[320px] bg-secondary/30" style={{ minHeight: '40%' }}>
                    <img src={activeSession.image} alt="Room" className="w-full h-full object-contain absolute inset-0" />

                    {(isAnalyzing || isSSEStreaming) && activeSession.id === activeSessionId && (
                      <div className="absolute inset-0 bg-black/10 backdrop-blur-[2px] z-10 flex items-center justify-center">
                          <div className="bg-white/90 backdrop-blur-md px-6 py-3 rounded-full shadow-lg flex items-center gap-3">
                            <ScanLine className="w-5 h-5 text-primary animate-pulse" />
                            <span className="font-medium text-primary">
                              {streamingPhase === "thinking" ? thinkingContent : (streamingContent || "Scanning room...")}
                            </span>
                          </div>
                      </div>
                    )}

                    {/* Light condition badges - Only show if not analyzing */}
                    {!isAnalyzing && (
                      <>
                        <motion.div
                          initial={{ scale: 0, opacity: 0 }}
                          animate={{ scale: 1, opacity: 1 }}
                          transition={{ delay: 0.5 }}
                          className="absolute top-[38%] left-[8%] z-20 flex items-center gap-1.5 bg-amber-50/95 border border-amber-200/60 rounded-full px-2.5 py-1 shadow-sm"
                        >
                          <span className="w-2 h-2 rounded-full bg-amber-400 shrink-0" />
                          <span className="text-[10px] font-medium text-amber-800 whitespace-nowrap">Bright indirect</span>
                        </motion.div>
                        <motion.div
                          initial={{ scale: 0, opacity: 0 }}
                          animate={{ scale: 1, opacity: 1 }}
                          transition={{ delay: 0.7 }}
                          className="absolute top-[32%] right-[6%] z-20 flex items-center gap-1.5 bg-green-50/95 border border-green-200/60 rounded-full px-2.5 py-1 shadow-sm"
                        >
                          <span className="w-2 h-2 rounded-full bg-green-500 shrink-0" />
                          <span className="text-[10px] font-medium text-green-800 whitespace-nowrap">Low light</span>
                        </motion.div>
                      </>
                    )}
                  </div>


                  {/* Recommendations Area - Show cards when available and chat is closed on mobile */}
                  {activeSession.recommendations.length > 0 && !showMobileChat && (
                    <motion.div
                      initial={{ y: 50, opacity: 0 }}
                      animate={{ y: 0, opacity: 1 }}
                      className="md:hidden bg-background/95 backdrop-blur-sm border-t border-border p-3 sm:p-4 shrink-0"
                    >
                       <div className="flex items-center justify-between mb-3 sm:mb-4">
                          <h3 className="font-serif font-bold text-base sm:text-lg">Plants for This Space</h3>
                          <Badge variant="secondary" className="bg-secondary text-secondary-foreground text-xs sm:text-sm">
                             {activeSession.recommendations.length} Plants Found
                          </Badge>
                       </div>
                       <div className="flex flex-row flex-nowrap gap-3 overflow-x-auto overflow-y-visible pb-4 pt-1 snap-x snap-mandatory scrollbar-thin scrollbar-thumb-border scrollbar-track-transparent">
                         {activeSession.recommendations.map((plant, idx) => (
                           <div key={plant.id} className="w-[170px] min-w-[170px] sm:w-[180px] sm:min-w-[180px] snap-start shrink-0">
                             <PlantCard plant={plant} index={idx} onSelect={setSelectedPlant} />
                           </div>
                         ))}
                       </div>
                    </motion.div>
                  )}

                  {/* Desktop: Always show cards (chat is in sidebar) */}
                  {activeSession.recommendations.length > 0 && (
                    <motion.div
                      initial={{ y: 50, opacity: 0 }}
                      animate={{ y: 0, opacity: 1 }}
                      className="hidden md:block bg-background/95 backdrop-blur-sm border-t border-border p-3 sm:p-4 shrink-0"
                    >
                       <div className="flex items-center justify-between mb-3 sm:mb-4">
                          <h3 className="font-serif font-bold text-base sm:text-lg">Plants for This Space</h3>
                          <Badge variant="secondary" className="bg-secondary text-secondary-foreground text-xs sm:text-sm">
                             {activeSession.recommendations.length} Plants Found
                          </Badge>
                       </div>
                       <div className="flex flex-row flex-nowrap gap-4 overflow-x-auto overflow-y-visible pb-4 pt-1 snap-x snap-mandatory scrollbar-thin scrollbar-thumb-border scrollbar-track-transparent">
                         {activeSession.recommendations.map((plant, idx) => (
                           <div key={plant.id} className="w-[160px] min-w-[160px] lg:w-[180px] lg:min-w-[180px] snap-start shrink-0">
                             <PlantCard plant={plant} index={idx} onSelect={setSelectedPlant} />
                           </div>
                         ))}
                       </div>
                    </motion.div>
                  )}

                  {isAnalyzing && activeSession.recommendations.length === 0 && !showMobileChat && (
                    <div className="flex gap-4 px-4 pb-4">
                      {[1, 2, 3].map((i) => (
                        <div key={i} className="h-[255px] w-[170px] min-w-[170px] animate-pulse rounded-xl bg-secondary/50" />
                      ))}
                    </div>
                  )}

                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={(e) => { e.stopPropagation(); setActiveSessionId(null); }}
                    className="absolute top-4 right-4 rounded-full bg-white/80 backdrop-blur shadow-sm hover:bg-white z-30"
                  >
                    <X className="w-4 h-4 mr-2" /> Close View
                  </Button>
                </motion.div>
              ) : (
                <motion.div
                  key="empty"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  className="absolute inset-0 flex flex-col items-center justify-center p-4 sm:p-8 text-center"
                >
                  <div className="w-16 h-16 sm:w-20 sm:h-20 bg-secondary rounded-full flex items-center justify-center mb-3 sm:mb-4 group hover:scale-105 transition-transform cursor-pointer" onClick={() => (document.querySelector('input[type="file"]') as HTMLInputElement)?.click()}>
                    <Upload className="w-6 h-6 sm:w-8 sm:h-8 text-muted-foreground group-hover:text-primary transition-colors" />
                  </div>
                  <h3 className="text-lg sm:text-xl font-serif font-semibold text-foreground">Find Your Plants</h3>
                  <p className="text-sm sm:text-base text-muted-foreground mb-4 sm:mb-6 max-w-xs">
                    Drop a photo of your space here, or upload it in the chat to get started.
                  </p>
                  <div className="flex gap-3">
                     <Button variant="outline" onClick={useDemo} className="rounded-full text-sm">
                      <Sparkles className="w-4 h-4 mr-2 text-primary" />
                      Use Demo Room
                    </Button>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </div>

          {/* Mobile: Chat tab content */}
          {showMobileChat && (
            <div className="md:hidden flex flex-col h-full overflow-hidden col-span-full">
              {/* Mini room preview strip — only if there's an active session */}
              {activeSession && (
                <div className="shrink-0 border-b border-border bg-background">
                  <div
                    className="relative h-14 overflow-hidden cursor-pointer"
                    onClick={() => setShowMobileChat(false)}
                  >
                    <img
                      src={activeSession.image}
                      alt="Active space"
                      className="w-full h-full object-cover opacity-80"
                    />
                    <div className="absolute inset-0 bg-gradient-to-r from-black/40 to-transparent flex items-center px-3 gap-2">
                      <div className="w-2 h-2 rounded-full bg-primary animate-pulse shrink-0" />
                      <span className="text-white text-xs font-medium">Placement preview · active</span>
                    </div>
                    <div className="absolute right-3 top-1/2 -translate-y-1/2 flex items-center gap-1 text-white/80 text-[10px]">
                      View in My Space
                      <svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M7 17L17 7M7 7h10v10"/>
                      </svg>
                    </div>
                  </div>
                </div>
              )}
              <ChatInterface
                messages={messages}
                onSendMessage={handleSendMessage}
                onFileUpload={handleFileUpload}
                onClearPendingImage={clearPendingImage}
                pendingImagePreview={pendingImage?.preview}
                onSessionSelect={handleSessionSelect}
                activeSessionId={activeSessionId}
                analyzing={isAnalyzing}
                disabled={isRateLimited}
                disabledMessage="Sign up to continue chatting"
                className="flex-1 rounded-none border-0 shadow-none"
                streamingPhase={streamingPhase}
                streamingContent={streamingPhase === "thinking" ? thinkingContent : accumulatedTokens}
              />
            </div>
          )}

          {/* Right Column: Desktop Chat Feed - Hidden on mobile */}
          <div className="hidden md:block md:col-span-5 lg:col-span-4 h-full overflow-hidden">
            <ChatInterface
              messages={messages}
              onSendMessage={handleSendMessage}
              onFileUpload={handleFileUpload}
              onClearPendingImage={clearPendingImage}
              pendingImagePreview={pendingImage?.preview}
              onSessionSelect={handleSessionSelect}
              activeSessionId={activeSessionId}
              analyzing={isAnalyzing}
              disabled={isRateLimited}
              disabledMessage="Sign up to continue chatting"
              className="h-full"
              streamingPhase={streamingPhase}
              streamingContent={streamingPhase === "thinking" ? thinkingContent : accumulatedTokens}
            />
          </div>

        </main>

      {selectedPlant && (
        <PlantDetailPanel
          plant={selectedPlant}
          onClose={() => setSelectedPlant(null)}
        />
      )}

    </div>
  );
}
