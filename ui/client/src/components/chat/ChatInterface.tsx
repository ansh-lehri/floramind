import { useState, useRef, useEffect } from "react";
import { motion } from "framer-motion";
import { Send, Bot, User, Sparkles, Image as ImageIcon, Paperclip, X, ArrowUpRight, SlidersHorizontal } from "lucide-react";
import type { StreamingPhase } from "@/hooks/use-streaming-chat";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Message, Plant } from "@/lib/mock-data";
import { PlantCard } from "@/components/plants/PlantCard";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { ZoneSelectionCards } from "@/components/chat/ZoneSelectionCards";
import { PendingZoneChips } from "@/components/chat/PendingZoneChips";
import { ClarificationButtons } from "@/components/chat/ClarificationButtons";
import { FollowUpPills } from "@/components/chat/FollowUpPills";

interface ChatInterfaceProps {
  messages: Message[];
  onSendMessage: (content: string) => void;
  onFileUpload: (file: File) => void;
  onClearPendingImage?: () => void;
  pendingImagePreview?: string | null;
  onSessionSelect: (sessionId: string | undefined) => void;
  activeSessionId: string | null;
  analyzing: boolean;
  disabled?: boolean;
  disabledMessage?: string;
  className?: string;
  // SSE Streaming props
  streamingPhase?: StreamingPhase;
  streamingContent?: string;
}

const PREFERENCE_GROUPS = [
  {
    id: "type",
    label: "Plant Type",
    options: [
      { id: "flowering", label: "Flowering" },
      { id: "foliage", label: "Foliage / Decorative" },
      { id: "succulent", label: "Succulents & Cacti" },
      { id: "edible", label: "Herbs & Edibles" },
    ]
  },
  {
    id: "environment",
    label: "Environment",
    options: [
      { id: "pet-friendly", label: "Pet Friendly" },
      { id: "low-light", label: "Low Light Tolerant" },
      { id: "air-purifying", label: "Air Purifying" },
    ]
  },
  {
    id: "care",
    label: "Care Level",
    options: [
      { id: "low-maintenance", label: "Low Maintenance" },
      { id: "drought-tolerant", label: "Drought Tolerant" },
    ]
  }
];

// Helper to find label by id across all groups
const getPreferenceLabel = (id: string) => {
  for (const group of PREFERENCE_GROUPS) {
    const option = group.options.find(opt => opt.id === id);
    if (option) return option.label;
  }
  return id;
};

export function ChatInterface({
  messages,
  onSendMessage,
  onFileUpload,
  onClearPendingImage,
  pendingImagePreview,
  onSessionSelect,
  activeSessionId,
  analyzing,
  disabled = false,
  disabledMessage,
  className,
  streamingPhase = "idle",
  streamingContent = ""
}: ChatInterfaceProps) {
  const [input, setInput] = useState("");
  const [selectedPreferences, setSelectedPreferences] = useState<string[]>([]);
  const [isPopoverOpen, setIsPopoverOpen] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Use passed pendingImagePreview for display
  const previewImage = pendingImagePreview || null;

  // Auto-scroll to bottom
  useEffect(() => {
    if (scrollRef.current) {
      const scrollContainer = scrollRef.current.querySelector('[data-radix-scroll-area-viewport]');
      if (scrollContainer) {
        scrollContainer.scrollTop = scrollContainer.scrollHeight;
      }
    }
  }, [messages, analyzing]);

  const handleSend = () => {
    if (disabled) return;
    if (!input.trim() && !previewImage && selectedPreferences.length === 0) return;

    // Construct message from input + preferences
    let finalMessage = input.trim();

    if (selectedPreferences.length > 0) {
      const prefText = `Preferences: ${selectedPreferences.map(p => getPreferenceLabel(p)).join(", ")}`;
      finalMessage = finalMessage ? `${finalMessage}\n\n${prefText}` : prefText;

      // Reset preferences after sending
      setSelectedPreferences([]);
    }

    // Send the message - parent handles pending image
    onSendMessage(finalMessage);

    setInput("");
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      // Call parent's file upload handler which stages the file
      onFileUpload(file);
    }
    // Reset the input so the same file can be selected again
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const clearAttachment = () => {
    onClearPendingImage?.();
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const togglePreference = (id: string) => {
    setSelectedPreferences(prev => 
      prev.includes(id) ? prev.filter(p => p !== id) : [...prev, id]
    );
  };

  return (
    <div className={`flex flex-col bg-card/50 backdrop-blur-sm rounded-xl sm:rounded-2xl border border-border shadow-lg overflow-hidden h-full ${className}`}>
      <div className="p-3 sm:p-4 border-b border-border bg-card/80 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="bg-primary/10 p-1.5 sm:p-2 rounded-full">
             <Sparkles className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-primary" />
          </div>
          <div>
            <h3 className="font-serif font-bold text-sm sm:text-base text-foreground">Flora Assistant</h3>
            <p className="text-[10px] sm:text-xs text-muted-foreground">Plant Expert</p>
          </div>
        </div>
      </div>

      <ScrollArea className="flex-1 p-3 sm:p-4" ref={scrollRef}>
        <div className="space-y-4 sm:space-y-6">
          {messages.map((msg) => (
            <motion.div
              key={msg.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              className={`flex gap-2 sm:gap-3 ${msg.role === "user" ? "flex-row-reverse" : ""}`}
            >
              <Avatar className="w-7 h-7 sm:w-8 sm:h-8 border border-border mt-1 shrink-0">
                {msg.role === "system" ? (
                  <AvatarFallback className="bg-primary/10 text-primary"><Bot size={12} className="sm:w-3.5 sm:h-3.5" /></AvatarFallback>
                ) : (
                  <AvatarFallback className="bg-secondary text-secondary-foreground"><User size={12} className="sm:w-3.5 sm:h-3.5" /></AvatarFallback>
                )}
              </Avatar>

              <div className={`flex flex-col gap-2 max-w-[90%] sm:max-w-[85%] md:max-w-[80%] ${msg.role === "user" ? "items-end" : "items-start"}`}>

                {/* Text Content */}
                {msg.content && (
                  <div
                    className={`px-3 py-2 sm:px-4 sm:py-3 text-xs sm:text-sm leading-relaxed rounded-xl sm:rounded-2xl whitespace-pre-wrap ${
                      msg.role === "user"
                        ? "bg-primary text-primary-foreground rounded-tr-none"
                        : "bg-card text-foreground border border-border rounded-tl-none shadow-sm"
                    }`}
                  >
                    {msg.content}
                  </div>
                )}

                {/* Image Attachment in Chat (Clickable to Restore) */}
                {msg.type === "image" && msg.attachmentUrl && (
                  <div
                    className={`mt-1 rounded-lg sm:rounded-xl overflow-hidden border-2 transition-all cursor-pointer max-w-[200px] sm:max-w-[280px] group relative ${
                       msg.sessionId === activeSessionId
                         ? "border-primary ring-2 ring-primary/20 shadow-md"
                         : "border-border hover:border-primary/50 opacity-90 hover:opacity-100"
                    }`}
                    onClick={() => {
                      if (msg.sessionId) {
                        onSessionSelect(msg.sessionId);
                      }
                    }}
                  >
                    <img src={msg.attachmentUrl} alt="Uploaded room" className="w-full h-auto" />

                    {msg.sessionId !== activeSessionId && (
                      <div className="absolute inset-0 bg-black/30 opacity-0 group-hover:opacity-100 flex items-center justify-center transition-opacity">
                         <div className="bg-card text-primary px-3 py-1.5 rounded-full text-xs font-medium flex items-center shadow-lg transform scale-95 group-hover:scale-100 transition-transform">
                            View Analysis <ArrowUpRight className="w-3 h-3 ml-1" />
                         </div>
                      </div>
                    )}

                    {msg.sessionId === activeSessionId && (
                       <div className="absolute top-2 right-2 bg-primary text-primary-foreground text-[10px] px-2 py-0.5 rounded-full shadow-sm font-medium animate-pulse">
                         Active
                       </div>
                    )}
                  </div>
                )}

                {/* Recommendation Summary in Chat */}
                {msg.type === "recommendation" && msg.recommendations && (
                  <div
                    className={`mt-2 w-full rounded-lg sm:rounded-xl p-2 sm:p-3 cursor-pointer transition-all ${
                      msg.sessionId === activeSessionId
                        ? "bg-primary/10 border-2 border-primary/30 shadow-sm"
                        : "bg-secondary/30 border border-border hover:bg-secondary/50 hover:border-primary/30"
                    }`}
                    onClick={() => {
                      if (msg.sessionId) {
                        onSessionSelect(msg.sessionId);
                      }
                    }}
                  >
                     <div className="flex items-center justify-between mb-1.5 sm:mb-2">
                       <span className="text-[10px] sm:text-xs font-medium text-muted-foreground">Your Plant Matches</span>
                       {msg.sessionId === activeSessionId && (
                          <span className="w-2 h-2 bg-primary rounded-full animate-pulse"></span>
                       )}
                     </div>
                     <div className="flex gap-1.5 sm:gap-2 overflow-hidden">
                        {msg.recommendations.slice(0, 3).map(plant => (
                           <div key={plant.id} className="w-10 h-10 sm:w-12 sm:h-12 rounded-md sm:rounded-lg bg-card border border-border overflow-hidden shrink-0">
                              <img src={plant.image} alt={plant.name} className="w-full h-full object-contain p-0.5 sm:p-1" />
                           </div>
                        ))}
                        {msg.recommendations.length > 3 && (
                           <div className="w-10 h-10 sm:w-12 sm:h-12 rounded-md sm:rounded-lg bg-card border border-border flex items-center justify-center text-[10px] sm:text-xs text-muted-foreground shrink-0">
                             +{msg.recommendations.length - 3}
                           </div>
                        )}
                     </div>
                     {/* Plant names and basic info - show all */}
                     <div className="mt-1.5 sm:mt-2 text-[10px] sm:text-xs text-muted-foreground space-y-0.5 sm:space-y-1">
                        {msg.recommendations.map((plant) => (
                          <div key={plant.id} className="flex items-center gap-1.5">
                            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                              plant.careLevel === "Easy" ? "bg-green-500" :
                              plant.careLevel === "Medium" ? "bg-amber-500" : "bg-red-500"
                            }`} />
                            <span className="font-medium text-foreground truncate">{plant.name}</span>
                            <span className="text-muted-foreground/70 hidden sm:inline">
                              · {plant.lightRequirement} light · {plant.careLevel} care
                            </span>
                            {plant.toxicToPets ? (
                              <span className="ml-1 text-[9px] font-semibold text-red-600">⚠ Pets</span>
                            ) : (
                              <span className="ml-1 text-[9px] font-semibold text-green-600">✓ Safe</span>
                            )}
                          </div>
                        ))}
                     </div>
                     <div className={`mt-1.5 sm:mt-2 text-[10px] sm:text-xs font-medium flex items-center ${
                       msg.sessionId === activeSessionId ? "text-primary/70" : "text-primary"
                     }`}>
                        {msg.sessionId === activeSessionId ? (
                          <>View all in My Space <ArrowUpRight className="w-3 h-3 ml-1" /></>
                        ) : (
                          <>View in My Space <ArrowUpRight className="w-3 h-3 ml-1" /></>
                        )}
                     </div>
                  </div>
                )}

                {msg.type === "zone_selection" && msg.zones && (
                  <ZoneSelectionCards
                    zones={msg.zones}
                    onSelect={(zoneId) => onSendMessage(`zone_selected:${zoneId}`)}
                  />
                )}

                {msg.type === "pending_zone_chips" && msg.pendingZones && (
                  <PendingZoneChips
                    zones={msg.pendingZones}
                    onSelect={(zoneId) => onSendMessage(`zone_selected:${zoneId}`)}
                  />
                )}

                {msg.type === "clarification" && msg.clarificationOptions && (
                  <ClarificationButtons
                    options={msg.clarificationOptions}
                    onSelect={(value) => onSendMessage(value)}
                  />
                )}

                {msg.followUpSuggestions && msg.followUpSuggestions.length > 0 && (
                  <FollowUpPills
                    suggestions={msg.followUpSuggestions}
                    onSelect={(suggestion) => onSendMessage(suggestion)}
                  />
                )}
              </div>
            </motion.div>
          ))}

          {/* Streaming/Analyzing Indicator */}
          {(analyzing || streamingPhase === "thinking" || streamingPhase === "streaming") && (
             <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="flex gap-2 sm:gap-3"
            >
              <Avatar className="w-7 h-7 sm:w-8 sm:h-8 border border-border shrink-0 mt-1">
                <AvatarFallback className="bg-primary/10 text-primary"><Bot size={12} className="sm:w-3.5 sm:h-3.5" /></AvatarFallback>
              </Avatar>
              <div className="bg-card text-foreground border border-border rounded-xl sm:rounded-2xl rounded-tl-none px-3 py-2 sm:px-4 sm:py-3 shadow-sm max-w-[90%] sm:max-w-[85%] md:max-w-[80%]">
                {streamingPhase === "thinking" ? (
                  // Thinking phase: show thinking text with bouncing dots
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-muted-foreground">
                      {streamingContent || "Analyzing room dynamics..."}
                    </span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "0ms" }}></span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "150ms" }}></span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "300ms" }}></span>
                  </div>
                ) : streamingPhase === "streaming" ? (
                  // Streaming phase: show accumulated tokens with cursor
                  <div className="text-xs sm:text-sm leading-relaxed">
                    {streamingContent}
                    <span className="inline-block w-0.5 h-4 bg-primary animate-pulse ml-0.5 align-middle" />
                  </div>
                ) : (
                  // Fallback for analyzing without SSE (legacy)
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-muted-foreground mr-2">Analyzing room dynamics...</span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "0ms" }}></span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "150ms" }}></span>
                    <span className="w-1.5 h-1.5 bg-primary rounded-full animate-bounce" style={{ animationDelay: "300ms" }}></span>
                  </div>
                )}
              </div>
            </motion.div>
          )}
        </div>
      </ScrollArea>

      <div className="p-3 sm:p-4 border-t border-border bg-card/80 shrink-0 space-y-2 sm:space-y-3">

        {/* Hint text - hidden on very small screens */}
        <div className="hidden xs:flex sm:flex items-center justify-between">
             <p className="text-[9px] sm:text-[10px] text-muted-foreground pl-1">
                <span className="font-semibold text-primary">Tip:</span> Use filters or tell me your needs
             </p>
             {selectedPreferences.length > 0 && (
               <div className="flex gap-1 overflow-hidden">
                 {selectedPreferences.slice(0, 3).map(id => (
                   <Badge key={id} variant="secondary" className="text-[10px] h-5 px-1.5 gap-1 shrink-0">
                     {getPreferenceLabel(id)}
                     <X className="w-2 h-2 cursor-pointer hover:text-destructive" onClick={() => togglePreference(id)} />
                   </Badge>
                 ))}
                 {selectedPreferences.length > 3 && (
                   <Badge variant="secondary" className="text-[10px] h-5 px-1.5">+{selectedPreferences.length - 3}</Badge>
                 )}
               </div>
             )}
        </div>

        {/* File Preview */}
        {previewImage && (
          <div className="mb-1 relative inline-block">
            <div className="relative rounded-md sm:rounded-lg overflow-hidden border border-border h-12 w-12 sm:h-16 sm:w-16 group">
              <img src={previewImage} alt="Preview" className="h-full w-full object-cover" />
              <button
                onClick={clearAttachment}
                className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity"
              >
                <X className="w-3 h-3 sm:w-4 sm:h-4 text-white" />
              </button>
            </div>
          </div>
        )}

        <div className="flex gap-2">
          <input 
            type="file" 
            ref={fileInputRef}
            className="hidden" 
            accept="image/*"
            onChange={handleFileSelect}
          />
          
          <Popover open={isPopoverOpen} onOpenChange={setIsPopoverOpen}>
            <PopoverTrigger asChild>
              <Button aria-label="Plant preferences filter" variant={selectedPreferences.length > 0 ? "default" : "outline"} size="icon" className="shrink-0 rounded-lg sm:rounded-xl transition-colors h-9 w-9 sm:h-10 sm:w-10">
                <SlidersHorizontal className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-[260px] sm:w-80 p-0" align="start">
               <div className="p-4 border-b border-border">
                   <h4 className="font-medium leading-none text-sm">Preferences</h4>
                   <p className="text-xs text-muted-foreground mt-1">Refine your plant recommendations.</p>
               </div>
               <ScrollArea className="h-[300px] p-4">
                 <div className="space-y-6">
                   {PREFERENCE_GROUPS.map((group) => (
                     <div key={group.id} className="space-y-3">
                       <h5 className="text-xs font-semibold text-primary uppercase tracking-wider">{group.label}</h5>
                       <div className="grid gap-3">
                          {group.options.map((option) => (
                            <div key={option.id} className="flex items-center space-x-2">
                              <Checkbox 
                                id={option.id} 
                                checked={selectedPreferences.includes(option.id)}
                                onCheckedChange={() => togglePreference(option.id)}
                              />
                              <Label htmlFor={option.id} className="text-sm font-normal cursor-pointer select-none">{option.label}</Label>
                            </div>
                          ))}
                       </div>
                     </div>
                   ))}
                 </div>
               </ScrollArea>
               <div className="p-3 bg-secondary/20 border-t border-border flex justify-between items-center">
                  <span className="text-xs text-muted-foreground">{selectedPreferences.length} selected</span>
                  {selectedPreferences.length > 0 && (
                    <Button variant="ghost" size="sm" onClick={() => setSelectedPreferences([])} className="h-7 text-xs hover:text-destructive">
                      Clear All
                    </Button>
                  )}
               </div>
            </PopoverContent>
          </Popover>

          <Button
            aria-label="Attach image"
            variant="outline"
            size="icon"
            className="shrink-0 rounded-lg sm:rounded-xl h-9 w-9 sm:h-10 sm:w-10"
            onClick={() => fileInputRef.current?.click()}
          >
            <Paperclip className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-muted-foreground" />
          </Button>

          <Input
            placeholder={disabled ? (disabledMessage || "Chat disabled") : "Type a message..."}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !disabled && handleSend()}
            disabled={disabled}
            className="rounded-lg sm:rounded-xl bg-white/50 border-border/60 focus-visible:ring-primary/20 h-9 sm:h-10 text-sm"
          />

          <Button
            aria-label="Send message"
            onClick={handleSend}
            size="icon"
            disabled={disabled}
            className="rounded-lg sm:rounded-xl bg-primary hover:bg-primary/90 shrink-0 disabled:opacity-50 h-9 w-9 sm:h-10 sm:w-10"
          >
            <Send className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}
