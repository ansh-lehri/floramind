import { Plant } from "@/lib/mock-data";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { useEffect, useState } from "react";
import { ArrowLeft, X } from "lucide-react";

function VerifyBadge({ source }: { source: "verified" | "estimated" }) {
  if (source === "verified") {
    return (
      <span className="ml-1 inline-flex items-center gap-0.5 rounded border border-green-100 bg-green-50 px-1 py-0.5 text-[8px] font-semibold uppercase text-green-700">
        <span className="h-1 w-1 rounded-full bg-green-600" />
        Verified
      </span>
    );
  }

  return (
    <span className="ml-1 inline-flex items-center gap-0.5 rounded border border-amber-100 bg-amber-50 px-1 py-0.5 text-[8px] font-semibold uppercase text-amber-700">
      <span className="h-1 w-1 rounded-full bg-amber-500" />
      Est.
    </span>
  );
}

function DetailSection({ title, badge, children }: { title: string; badge?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mt-3 border-t border-border pt-3">
      <div className="mb-2 flex items-center gap-2">
        <h4 className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">{title}</h4>
        {badge}
      </div>
      {children}
    </div>
  );
}

function DetailField({
  label,
  value,
  source,
  color,
}: {
  label: string;
  value: string | null;
  source?: "verified" | "estimated";
  color?: "green" | "amber" | "red";
}) {
  if (!value) return null;
  return (
    <div className="rounded-md bg-secondary/50 p-2">
      <div className="flex items-center gap-1 text-[9px] uppercase tracking-wide text-muted-foreground">
        {label}
        {source && <VerifyBadge source={source} />}
      </div>
      <div
        className={cn("mt-0.5 text-xs font-medium", {
          "text-green-600": color === "green",
          "text-amber-600": color === "amber",
          "text-red-500": color === "red",
        })}
      >
        {value}
      </div>
    </div>
  );
}

function useMobileSheet(): boolean {
  const [isMobile, setIsMobile] = useState(false);
  useEffect(() => {
    const mql = window.matchMedia("(max-width: 767px)");
    const update = () => setIsMobile(mql.matches);
    update();
    mql.addEventListener("change", update);
    return () => mql.removeEventListener("change", update);
  }, []);
  return isMobile;
}

interface PlantDetailPanelProps {
  plant: Plant;
  onClose: () => void;
}

export function PlantDetailPanel({ plant, onClose }: PlantDetailPanelProps) {
  const isMobile = useMobileSheet();

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent side={isMobile ? "bottom" : "right"} className="w-full overflow-y-auto p-0 sm:max-w-md">
        <div className="sticky top-0 z-20 border-b border-border bg-background/95 px-3 py-2 backdrop-blur-sm">
          <div className="flex items-center justify-between">
            <Button variant="ghost" size="sm" onClick={onClose} className="h-8 rounded-full">
              <ArrowLeft className="mr-1 h-4 w-4" />
              Back
            </Button>
            <SheetClose asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close plant details"
                onClick={onClose}
                className="h-8 w-8 rounded-full"
              >
                <X className="h-4 w-4" />
              </Button>
            </SheetClose>
          </div>
        </div>
        <div className="h-36 bg-secondary/50">
          <img src={plant.image} alt={plant.name} className="h-full w-full object-contain p-3" />
        </div>
        <div className="p-4">
          <SheetHeader className="mb-2 space-y-0">
            <SheetTitle className="font-serif text-xl">{plant.name}</SheetTitle>
            <p className="text-xs italic text-muted-foreground">{plant.scientificName}</p>
          </SheetHeader>

          <div className="mb-3 flex flex-wrap gap-1.5">
            {plant.styleTags.map((tag) => (
              <span key={tag} className="rounded-md bg-secondary px-2 py-0.5 text-[10px] text-muted-foreground">
                {tag}
              </span>
            ))}
          </div>

          <div className="mb-3 rounded-md bg-secondary/60 p-2 text-[10px] text-muted-foreground">
            <span className="mr-2 inline-flex items-center">
              <VerifyBadge source="verified" />
            </span>
            authoritative source
            <span className="mx-2 inline-flex items-center">
              <VerifyBadge source="estimated" />
            </span>
            AI estimated
          </div>

          <DetailSection title="Care Requirements">
            <div className="grid grid-cols-2 gap-2">
              <DetailField label="Light" value={plant.lightRequirement} source={plant.lightSource} />
              <DetailField label="Water" value={plant.waterRequirement} source={plant.waterSource} />
              <DetailField label="Humidity" value={plant.humidity} source={plant.humiditySource} color="green" />
              <DetailField label="Drought" value={plant.droughtTolerance} source={plant.droughtSource} color="amber" />
              <DetailField label="Temp" value={plant.temperatureRange} source={plant.temperatureSource} />
              <DetailField label="Fertilize" value={plant.fertilizeFrequency} source={plant.fertilizeSource} />
              <DetailField label="Growth" value={plant.growthRate} source={plant.growthRateSource} color="green" />
              <DetailField label="Beginner" value={plant.beginnerFriendly ? "Yes" : "No"} source="estimated" />
            </div>
          </DetailSection>

          <DetailSection title="Safety" badge={<span className="text-[10px] font-semibold text-green-700">ASPCA</span>}>
            <div className="flex flex-wrap gap-1.5">
              {plant.toxicToPets ? (
                <span className="rounded-md bg-red-50 px-2 py-1 text-[10px] font-medium text-red-700">Toxic to pets</span>
              ) : (
                <span className="rounded-md bg-green-50 px-2 py-1 text-[10px] font-medium text-green-700">Pet safe</span>
              )}
              {plant.toxicToKids ? (
                <span className="rounded-md bg-red-50 px-2 py-1 text-[10px] font-medium text-red-700">Unsafe for kids</span>
              ) : (
                <span className="rounded-md bg-green-50 px-2 py-1 text-[10px] font-medium text-green-700">Safe for kids</span>
              )}
              {plant.irritantSap && (
                <span className="rounded-md bg-amber-50 px-2 py-1 text-[10px] font-medium text-amber-700">Irritant sap</span>
              )}
            </div>
          </DetailSection>

          <DetailSection title="Placement">
            <div className="grid grid-cols-2 gap-2">
              <DetailField label="Best spots" value={plant.bestSpots.join(", ")} />
              <DetailField label="Clearance" value={plant.minClearanceCm ? `${plant.minClearanceCm}cm` : null} />
              <DetailField label="Mess" value={plant.messLevel} source="estimated" color="amber" />
              <DetailField label="Pests" value={plant.pestRisk} source="estimated" color="amber" />
            </div>
          </DetailSection>

          <DetailSection title="Appearance">
            <div className="grid grid-cols-2 gap-2">
              <DetailField label="Leaf size" value={plant.leafSize} />
              <DetailField label="Colors" value={plant.colors} />
              <DetailField label="Flowering" value={plant.flowering} source={plant.floweringSource} />
              <DetailField label="Fragrance" value={plant.fragrance} />
            </div>
          </DetailSection>

          <DetailSection title="Extras">
            <div className="grid grid-cols-2 gap-2">
              <DetailField label="Edible" value={plant.isEdible === null ? null : plant.isEdible ? "Yes" : "No"} source={plant.edibleSource} />
              <DetailField label="Nurseries" value={plant.commonInNurseries} />
              <DetailField label="Allergen risk" value={plant.allergenRisk} source="estimated" />
            </div>
          </DetailSection>

          <div className="mt-4 flex items-center gap-3">
            <Button className="flex-1 rounded-lg">Save Plant</Button>
            <span className="text-sm text-muted-foreground">{plant.price}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="mt-2 inline-flex items-center text-sm font-medium text-primary/80 transition-colors hover:text-primary"
          >
            Back to My Space
          </button>
        </div>
      </SheetContent>
    </Sheet>
  );
}
