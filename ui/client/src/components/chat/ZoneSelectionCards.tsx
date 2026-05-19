import { ZoneOption } from "@/lib/mock-data";

interface ZoneSelectionCardsProps {
  zones: ZoneOption[];
  onSelect: (zoneId: string) => void;
}

export function ZoneSelectionCards({ zones, onSelect }: ZoneSelectionCardsProps) {
  return (
    <div className="mt-2 flex flex-col gap-2">
      {zones.map((zone) => (
        <button
          key={zone.zoneId}
          type="button"
          role="button"
          tabIndex={0}
          aria-label={`Start with ${zone.label}`}
          onClick={() => onSelect(zone.zoneId)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onSelect(zone.zoneId);
            }
          }}
          className="group flex min-h-[44px] items-center justify-between rounded-xl border border-border bg-card p-3 text-left shadow-sm transition-all hover:border-primary/40 hover:bg-card/80 focus-visible:outline-2 focus-visible:outline-primary/50 focus-visible:outline-offset-2"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-secondary text-base">
              {zone.icon}
            </div>
            <div>
              <div className="text-sm font-semibold">{zone.label}</div>
              <div className="text-[10px] text-muted-foreground">{zone.meta}</div>
            </div>
          </div>
          <span className="rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground opacity-80 transition-opacity group-hover:opacity-100">
            Start
          </span>
        </button>
      ))}
    </div>
  );
}
