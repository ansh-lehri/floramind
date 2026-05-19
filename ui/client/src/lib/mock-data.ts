import monsteraImg from "@assets/generated_images/potted_monstera_deliciosa_plant.png";
import snakeImg from "@assets/generated_images/potted_snake_plant.png";
import fiddleImg from "@assets/generated_images/potted_fiddle_leaf_fig.png";
import peaceImg from "@assets/generated_images/potted_peace_lily.png";

export interface Plant {
  id: string;
  name: string;
  scientificName: string;
  description: string;
  careLevel: "Easy" | "Medium" | "Hard";
  lightRequirement: "Low" | "Medium" | "High";
  waterRequirement: "Low" | "Medium" | "High";
  price: string;
  image: string;
  position: { x: number; y: number };
  toxicToPets: boolean;
  toxicToKids: boolean;
  petSafetySource: "verified" | "estimated";
  beginnerFriendly: boolean;
  humidity: "Low" | "Medium" | "High" | null;
  humiditySource: "verified" | "estimated";
  droughtTolerance: "Low" | "Medium" | "High" | null;
  droughtSource: "verified" | "estimated";
  temperatureRange: string | null;
  temperatureSource: "verified" | "estimated";
  growthRate: "Slow" | "Medium" | "Fast" | null;
  growthRateSource: "verified" | "estimated";
  fertilizeFrequency: string | null;
  fertilizeSource: "verified" | "estimated";
  lightSource: "verified" | "estimated";
  waterSource: "verified" | "estimated";
  styleTags: string[];
  bestSpots: string[];
  minClearanceCm: number | null;
  messLevel: "Low" | "Medium" | "High" | null;
  pestRisk: "Low" | "Medium" | "High" | null;
  leafSize: string | null;
  colors: string | null;
  flowering: string | null;
  floweringSource: "verified" | "estimated";
  fragrance: string | null;
  isEdible: boolean | null;
  edibleSource: "verified" | "estimated";
  commonInNurseries: "Rare" | "Common" | "Very common" | null;
  irritantSap: boolean;
  allergenRisk: "Low" | "Medium" | "High" | null;
}

export const MOCK_PLANTS: Plant[] = [
  {
    id: "1",
    name: "Monstera Deliciosa",
    scientificName: "Monstera deliciosa",
    description: "The Swiss Cheese Plant is famous for its natural leaf holes. Perfect for adding a tropical feel to any room.",
    careLevel: "Medium",
    lightRequirement: "Medium",
    waterRequirement: "Medium",
    price: "$45",
    image: monsteraImg,
    position: { x: 20, y: 60 },
    toxicToPets: true,
    toxicToKids: false,
    petSafetySource: "verified",
    beginnerFriendly: true,
    humidity: "High",
    humiditySource: "estimated",
    droughtTolerance: "Medium",
    droughtSource: "estimated",
    temperatureRange: "18-30C",
    temperatureSource: "verified",
    growthRate: "Fast",
    growthRateSource: "estimated",
    fertilizeFrequency: "Monthly",
    fertilizeSource: "estimated",
    lightSource: "verified",
    waterSource: "verified",
    styleTags: ["Tropical", "Statement plant", "Air purifying"],
    bestSpots: ["Floor", "Shelf"],
    minClearanceCm: 60,
    messLevel: "Medium",
    pestRisk: "Medium",
    leafSize: "Giant (>15in)",
    colors: "Deep green",
    flowering: "Rare indoors",
    floweringSource: "verified",
    fragrance: "None",
    isEdible: true,
    edibleSource: "verified",
    commonInNurseries: "Very common",
    irritantSap: true,
    allergenRisk: "Medium",
  },
  {
    id: "2",
    name: "Snake Plant",
    scientificName: "Dracaena trifasciata",
    description: "Indestructible and architectural. This plant thrives on neglect and purifies the air.",
    careLevel: "Easy",
    lightRequirement: "Low",
    waterRequirement: "Low",
    price: "$30",
    image: snakeImg,
    position: { x: 80, y: 55 },
    toxicToPets: true,
    toxicToKids: false,
    petSafetySource: "verified",
    beginnerFriendly: true,
    humidity: "Low",
    humiditySource: "estimated",
    droughtTolerance: "High",
    droughtSource: "estimated",
    temperatureRange: "15-32C",
    temperatureSource: "verified",
    growthRate: "Slow",
    growthRateSource: "estimated",
    fertilizeFrequency: "Quarterly",
    fertilizeSource: "estimated",
    lightSource: "verified",
    waterSource: "verified",
    styleTags: ["Architectural", "Low maintenance", "Air purifying"],
    bestSpots: ["Corner", "Bedroom", "Desk"],
    minClearanceCm: 20,
    messLevel: "Low",
    pestRisk: "Low",
    leafSize: "Medium (8-12in)",
    colors: "Deep green variegated",
    flowering: "Rare indoors",
    floweringSource: "estimated",
    fragrance: "None",
    isEdible: false,
    edibleSource: "verified",
    commonInNurseries: "Very common",
    irritantSap: true,
    allergenRisk: "Low",
  },
  {
    id: "3",
    name: "Fiddle Leaf Fig",
    scientificName: "Ficus lyrata",
    description: "A stunning statement plant with large, violin-shaped leaves. Requires bright, filtered light.",
    careLevel: "Hard",
    lightRequirement: "High",
    waterRequirement: "Medium",
    price: "$85",
    image: fiddleImg,
    position: { x: 15, y: 40 },
    toxicToPets: true,
    toxicToKids: false,
    petSafetySource: "verified",
    beginnerFriendly: false,
    humidity: "High",
    humiditySource: "estimated",
    droughtTolerance: "Low",
    droughtSource: "estimated",
    temperatureRange: "18-29C",
    temperatureSource: "verified",
    growthRate: "Medium",
    growthRateSource: "estimated",
    fertilizeFrequency: "Bi-weekly (spring/summer)",
    fertilizeSource: "estimated",
    lightSource: "verified",
    waterSource: "verified",
    styleTags: ["Statement plant", "Modern", "Tall form"],
    bestSpots: ["Window side", "Living room floor"],
    minClearanceCm: 75,
    messLevel: "Medium",
    pestRisk: "High",
    leafSize: "Large (10-15in)",
    colors: "Glossy green",
    flowering: "Very rare indoors",
    floweringSource: "estimated",
    fragrance: "None",
    isEdible: false,
    edibleSource: "verified",
    commonInNurseries: "Common",
    irritantSap: true,
    allergenRisk: "Medium",
  },
  {
    id: "4",
    name: "Peace Lily",
    scientificName: "Spathiphyllum",
    description: "Elegant white blooms and lush dark leaves. It tells you when it's thirsty by drooping slightly.",
    careLevel: "Easy",
    lightRequirement: "Low",
    waterRequirement: "High",
    price: "$25",
    image: peaceImg,
    position: { x: 70, y: 70 },
    toxicToPets: true,
    toxicToKids: false,
    petSafetySource: "verified",
    beginnerFriendly: true,
    humidity: "Medium",
    humiditySource: "estimated",
    droughtTolerance: "Low",
    droughtSource: "estimated",
    temperatureRange: "18-30C",
    temperatureSource: "verified",
    growthRate: "Medium",
    growthRateSource: "estimated",
    fertilizeFrequency: "Monthly",
    fertilizeSource: "estimated",
    lightSource: "verified",
    waterSource: "verified",
    styleTags: ["Flowering", "Air purifying", "Compact"],
    bestSpots: ["Tabletop", "Low-light corner"],
    minClearanceCm: 25,
    messLevel: "Low",
    pestRisk: "Low",
    leafSize: "Medium (6-10in)",
    colors: "Deep green with white blooms",
    flowering: "Seasonal indoors",
    floweringSource: "verified",
    fragrance: "Mild floral",
    isEdible: false,
    edibleSource: "verified",
    commonInNurseries: "Very common",
    irritantSap: true,
    allergenRisk: "Low",
  },
];

export interface ZoneOption {
  zoneId: string;
  label: string;
  icon: string;
  meta: string;
  hasImage: boolean;
}

export interface ClarificationOption {
  id: string;
  icon: string;
  label: string;
  value: string;
}

export interface Message {
  id: string;
  role: "system" | "user" | "assistant";
  content: string;
  type?:
    | "text"
    | "image"
    | "recommendation"
    | "zone_selection"
    | "pending_zone_chips"
    | "clarification"
    | "follow_up";
  attachmentUrl?: string;
  recommendations?: Plant[];
  sessionId?: string;
  zones?: ZoneOption[];
  pendingZones?: ZoneOption[];
  clarificationOptions?: ClarificationOption[];
  followUpSuggestions?: string[];
}

export const INITIAL_CHAT_MESSAGES: Message[] = [
  {
    id: "1",
    role: "system",
    content: "Hi! I'm Flora, your plant advisor. Share a photo of your space and I'll find plants that thrive in your light and space.",
    type: "text"
  },
];
