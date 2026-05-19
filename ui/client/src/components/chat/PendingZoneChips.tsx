import { ZoneOption } from "@/lib/mock-data";

interface PendingZoneChipsProps {
  zones: ZoneOption[];
  onSelect: (zoneId: string) => void;
}

export function PendingZoneChips({ zones, onSelect }: PendingZoneChipsProps) {
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {zones.map((zone) => (
        <button
          key={zone.zoneId}
          type="button"
          onClick={() => onSelect(zone.zoneId)}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground shadow-sm transition-all hover:border-primary/40 hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary/50 focus-visible:outline-offset-2"
        >
          <span>{zone.icon}</span>
          {zone.label}
        </button>
      ))}
    </div>
  );
}
