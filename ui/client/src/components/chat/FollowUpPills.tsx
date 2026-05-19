interface FollowUpPillsProps {
  suggestions: string[];
  onSelect: (suggestion: string) => void;
}

export function FollowUpPills({ suggestions, onSelect }: FollowUpPillsProps) {
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {suggestions.map((suggestion, i) => (
        <button
          key={`${suggestion}-${i}`}
          type="button"
          onClick={() => onSelect(suggestion)}
          className="min-h-[36px] rounded-full border border-border bg-card px-3 py-1.5 text-[11px] text-muted-foreground shadow-sm transition-all hover:border-primary/40 hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary/50 focus-visible:outline-offset-2"
        >
          {suggestion}
        </button>
      ))}
    </div>
  );
}
