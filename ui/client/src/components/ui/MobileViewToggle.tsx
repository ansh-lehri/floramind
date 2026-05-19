import { Button } from "@/components/ui/button";
import { ImageIcon, MessageSquare } from "lucide-react";

interface MobileViewToggleProps {
  activeView: 'room' | 'chat';
  onViewChange: (view: 'room' | 'chat') => void;
  hasNewMessage?: boolean;
}

export function MobileViewToggle({ activeView, onViewChange, hasNewMessage }: MobileViewToggleProps) {
  return (
    <div className="md:hidden flex gap-2 p-2 bg-background/80 backdrop-blur-sm sticky top-0 z-10 border-b">
      <Button
        variant={activeView === 'room' ? 'default' : 'ghost'}
        size="sm"
        className="flex-1"
        onClick={() => onViewChange('room')}
      >
        <ImageIcon className="w-4 h-4 mr-2" />
        Room View
      </Button>
      <Button
        variant={activeView === 'chat' ? 'default' : 'ghost'}
        size="sm"
        className="flex-1 relative"
        onClick={() => onViewChange('chat')}
      >
        <MessageSquare className="w-4 h-4 mr-2" />
        Chat
        {hasNewMessage && activeView !== 'chat' && (
          <span className="absolute top-1 right-1 w-2 h-2 bg-red-500 rounded-full animate-pulse" />
        )}
      </Button>
    </div>
  );
}
