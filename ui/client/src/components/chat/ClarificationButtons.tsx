import { ClarificationOption } from "@/lib/mock-data";

interface ClarificationButtonsProps {
  options: ClarificationOption[];
  onSelect: (value: string) => void;
}

export function ClarificationButtons({ options, onSelect }: ClarificationButtonsProps) {
  return (
    <div className="mt-2 flex flex-col gap-1.5">
      {options.map((opt) => (
        <button
          key={opt.id}
          type="button"
          onClick={() => onSelect(opt.value)}
          className="flex min-h-[44px] items-center gap-2.5 rounded-xl border border-border bg-card px-3.5 py-2.5 text-left text-xs text-foreground shadow-sm transition-all hover:border-primary/40 hover:bg-card/80 focus-visible:outline-2 focus-visible:outline-primary/50 focus-visible:outline-offset-2"
        >
          <span className="text-sm">{opt.icon}</span>
          {opt.label}
        </button>
      ))}
    </div>
  );
}
