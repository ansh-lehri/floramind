import { motion } from "framer-motion";
import { Droplets, Sun } from "lucide-react";
import { Plant } from "@/lib/mock-data";
import { Card, CardContent, CardFooter } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useState } from "react";

interface PlantCardProps {
  plant: Plant;
  index: number;
  onSelect?: (plant: Plant) => void;
}

export function PlantCard({ plant, index, onSelect }: PlantCardProps) {
  const [imgFailed, setImgFailed] = useState(false);

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.1 }}
      className="h-full"
      onClick={() => onSelect?.(plant)}
    >
      <Card className="overflow-hidden border-0 shadow-md hover:shadow-xl transition-all duration-300 group bg-card/50 backdrop-blur-sm min-h-[255px] sm:min-h-[285px] md:min-h-[315px] w-full flex flex-col cursor-pointer">
        <div className="relative h-[95px] sm:h-[110px] md:h-[120px] overflow-hidden bg-white/50">
          {!imgFailed ? (
            <img
              src={plant.image}
              alt={plant.name}
              onError={() => setImgFailed(true)}
              className="w-full h-full object-contain p-2 sm:p-4 transform group-hover:scale-105 transition-transform duration-500"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-2xl sm:text-3xl">🪴</div>
          )}
          <div className="absolute top-2 right-2 sm:top-3 sm:right-3">
             <Badge variant="secondary" className="bg-white/80 backdrop-blur-sm text-primary border-0 font-medium text-[10px] sm:text-xs px-1.5 sm:px-2 py-0.5">
               {plant.careLevel} Care
             </Badge>
          </div>
        </div>

        <CardContent className="p-3 sm:p-4 md:p-5 flex-grow flex flex-col">
          {/* Name + scientific name */}
          <div className="mb-1.5">
            <h3 className="font-serif text-sm sm:text-lg md:text-xl font-bold text-foreground truncate">{plant.name}</h3>
            <p className="text-xs sm:text-sm text-muted-foreground italic truncate">{plant.scientificName}</p>
          </div>

          {/* Light + Water requirement tags — primary info */}
          <div className="flex gap-1.5 flex-wrap mb-2">
            <span className="inline-flex items-center gap-1 text-[10px] sm:text-xs bg-orange-50 text-orange-700 border border-orange-100 rounded-full px-2 py-0.5">
              <Sun className="w-2.5 h-2.5 sm:w-3 sm:h-3" />
              {plant.lightRequirement} light
            </span>
            <span className="inline-flex items-center gap-1 text-[10px] sm:text-xs bg-blue-50 text-blue-700 border border-blue-100 rounded-full px-2 py-0.5">
              <Droplets className="w-2.5 h-2.5 sm:w-3 sm:h-3" />
              {plant.waterRequirement} water
            </span>
          </div>

          <div className="flex gap-1 flex-wrap mb-1.5">
            {plant.toxicToPets && (
              <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-red-50 text-red-700 border border-red-100 rounded-full px-1.5 py-0.5">
                ⚠ Toxic to pets
              </span>
            )}
            {plant.toxicToKids && (
              <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-red-50 text-red-700 border border-red-100 rounded-full px-1.5 py-0.5">
                ⚠ Unsafe for kids
              </span>
            )}
            {!plant.toxicToPets && !plant.toxicToKids && (
              <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-green-50 text-green-700 border border-green-100 rounded-full px-1.5 py-0.5">
                ✓ Pet & child safe
              </span>
            )}
            {!plant.toxicToPets && plant.toxicToKids && (
              <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-green-50 text-green-700 border border-green-100 rounded-full px-1.5 py-0.5">
                ✓ Pet safe
              </span>
            )}
          </div>

          {/* Description */}
          <p className="text-xs sm:text-sm text-muted-foreground line-clamp-2 sm:line-clamp-2 leading-snug flex-1">
            {plant.description}
          </p>
        </CardContent>

        <CardFooter className="p-3 sm:p-4 md:p-5 pt-1 flex-shrink-0 flex items-center justify-between gap-2">
          <span className="text-sm sm:text-base font-semibold text-muted-foreground shrink-0">{plant.price}</span>
          <Button className="rounded-lg sm:rounded-xl bg-primary hover:bg-primary/90 h-8 sm:h-9 font-medium text-xs sm:text-sm px-3 sm:px-4">
            Save Plant
          </Button>
        </CardFooter>
      </Card>
    </motion.div>
  );
}
