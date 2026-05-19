import { MessageSquare, X } from "lucide-react";
import { Button } from "@/components/ui/button";

interface FloatingChatButtonProps {
  onClick: () => void;
  hasNewMessage?: boolean;
  isOpen?: boolean;
}

export function FloatingChatButton({ onClick, hasNewMessage, isOpen }: FloatingChatButtonProps) {
  return (
    <Button
      onClick={onClick}
      className="fixed bottom-6 right-6 md:hidden rounded-full w-14 h-14
                 shadow-lg hover:shadow-xl transition-all z-40
                 bg-primary hover:bg-primary/90"
      size="icon"
    >
      <div className="relative">
        {isOpen ? (
          <X className="w-6 h-6" />
        ) : (
          <>
            <MessageSquare className="w-6 h-6" />
            {hasNewMessage && (
              <span className="absolute -top-1 -right-1 w-3 h-3 bg-red-500 rounded-full animate-pulse border-2 border-white" />
            )}
          </>
        )}
      </div>
    </Button>
  );
}
