import type { Express, Request, Response } from "express";
import { createServer, type Server } from "http";
import { storage } from "./storage";

// Helper for async delays
const delay = (ms: number): Promise<void> => new Promise(r => setTimeout(r, ms));

// Mock plant data for SSE responses
const MOCK_PLANTS = [
  {
    id: "1",
    name: "Monstera Deliciosa",
    scientificName: "Monstera deliciosa",
    description: "A tropical plant with iconic split leaves that thrives in bright, indirect light.",
    careLevel: "Medium",
    lightRequirement: "Medium",
    waterRequirement: "Medium",
    price: "$45",
    image: "/attached_assets/generated_images/potted_monstera_deliciosa_plant.png",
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
    allergenRisk: "Medium"
  },
  {
    id: "2",
    name: "Snake Plant",
    scientificName: "Sansevieria trifasciata",
    description: "An extremely hardy plant that purifies air and tolerates low light conditions.",
    careLevel: "Easy",
    lightRequirement: "Low",
    waterRequirement: "Low",
    price: "$25",
    image: "/attached_assets/generated_images/potted_snake_plant.png",
    position: { x: 70, y: 40 },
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
    allergenRisk: "Low"
  },
  {
    id: "3",
    name: "Pothos",
    scientificName: "Epipremnum aureum",
    description: "A versatile trailing plant perfect for shelves and hanging baskets.",
    careLevel: "Easy",
    lightRequirement: "Low",
    waterRequirement: "Medium",
    price: "$15",
    image: "/attached_assets/generated_images/potted_pothos_plant.png",
    position: { x: 45, y: 25 },
    toxicToPets: true,
    toxicToKids: false,
    petSafetySource: "verified",
    beginnerFriendly: true,
    humidity: "Medium",
    humiditySource: "estimated",
    droughtTolerance: "Medium",
    droughtSource: "estimated",
    temperatureRange: "17-29C",
    temperatureSource: "verified",
    growthRate: "Fast",
    growthRateSource: "estimated",
    fertilizeFrequency: "Monthly",
    fertilizeSource: "estimated",
    lightSource: "verified",
    waterSource: "verified",
    styleTags: ["Trailing", "Versatile", "Easy care"],
    bestSpots: ["Shelf", "Hanging basket"],
    minClearanceCm: 25,
    messLevel: "Low",
    pestRisk: "Low",
    leafSize: "Small (4-8in)",
    colors: "Green with golden variegation",
    flowering: "Rare indoors",
    floweringSource: "estimated",
    fragrance: "None",
    isEdible: false,
    edibleSource: "verified",
    commonInNurseries: "Very common",
    irritantSap: true,
    allergenRisk: "Low"
  },
  {
    id: "4",
    name: "Fiddle Leaf Fig",
    scientificName: "Ficus lyrata",
    description: "A statement plant with large, violin-shaped leaves that adds drama to any space.",
    careLevel: "Hard",
    lightRequirement: "High",
    waterRequirement: "Medium",
    price: "$75",
    image: "/attached_assets/generated_images/potted_fiddle_leaf_fig.png",
    position: { x: 85, y: 70 },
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
    allergenRisk: "Medium"
  }
];

async function simulateZoneSelection(
  sendEvent: (type: string, data: object) => void,
  onComplete: () => void
) {
  await delay(500);
  sendEvent("thinking", { content: "Analyzing spaces in your request..." });
  await delay(1200);
  const response = `I can see two different spaces — which would you like to start with?
<floramind_event>
{"type":"zone_selection","zones":[{"zoneId":"living_room_1","label":"Living Room","icon":"🛋","meta":"Bright light · from message","hasImage":false},{"zoneId":"office_1","label":"Office","icon":"💼","meta":"Low light · from message","hasImage":false}]}
</floramind_event>`;

  const words = response.split(" ");
  for (const word of words) {
    sendEvent("token", { content: `${word} ` });
    await delay(50);
  }

  sendEvent("complete", {
    content: "I can see two different spaces — which would you like to start with?",
    recommendations: [],
  });
  onComplete();
}

// Simulate agent response with thinking, tokens, and complete events
// This simulates a real agentic response which takes ~60 seconds total
async function simulateAgentResponse(
  sendEvent: (type: string, data: object) => void,
  onComplete: () => void
) {
  console.log("[SSE] Starting agent simulation...");

  // Small initial delay to ensure client connection is ready
  await delay(500);

  // Phase 1: Extended thinking phases (8-12 seconds each = ~50 seconds total)
  // Real agentic responses involve multiple processing steps
  const thinkingPhases = [
    { phase: "analyzing", content: "🔍 Analyzing room layout and lighting conditions..." },
    { phase: "processing", content: "📐 Processing spatial dimensions and window positions..." },
    { phase: "identifying", content: "🌿 Identifying optimal plant placement zones..." },
    { phase: "evaluating", content: "☀️ Evaluating light levels throughout the day..." },
    { phase: "matching", content: "🎯 Matching plants to your space and preferences..." },
  ];

  for (let i = 0; i < thinkingPhases.length; i++) {
    const thinking = thinkingPhases[i];
    console.log(`[SSE] Thinking phase ${i + 1}/${thinkingPhases.length}: ${thinking.phase}`);
    sendEvent("thinking", thinking);
    // 8-12 seconds per phase to simulate real agent processing
    await delay(8000 + Math.random() * 4000);
  }

  console.log("[SSE] Starting token streaming...");

  // Phase 2: Token streaming (200-300ms per token for clearly visible streaming)
  const response = "I love this space! The natural light coming through those windows is fantastic for plants. Based on the layout and lighting conditions, I've identified several great spots for greenery. Here are my top recommendations that would thrive in your environment:";
  const words = response.split(" ");

  for (let i = 0; i < words.length; i++) {
    const word = words[i];
    sendEvent("token", { content: word + " " });
    // 200-300ms per word for clearly visible streaming
    await delay(200 + Math.random() * 100);
  }

  console.log("[SSE] Streaming complete, sending final response...");

  // Phase 3: Complete event with full data (small delay before final)
  await delay(500);
  sendEvent("complete", {
    content: response,
    recommendations: MOCK_PLANTS
  });

  console.log("[SSE] Agent simulation finished.");
  onComplete();
}

export async function registerRoutes(
  httpServer: Server,
  app: Express
): Promise<Server> {
  console.log("[Routes] Registering API routes...");

  // Simple test endpoint to verify routing works
  app.get("/api/test", (_req: Request, res: Response) => {
    console.log("[Routes] Test endpoint hit!");
    res.json({ ok: true, message: "API routing works!" });
  });

  // SSE streaming endpoint for chat responses
  app.get("/api/stream/:conversationId", (req: Request, res: Response) => {
    console.log("[Routes] SSE endpoint matched!");
    const { conversationId } = req.params;
    console.log(`\n========================================`);
    console.log(`[SSE] New connection for conversation: ${conversationId}`);
    console.log(`[SSE] Client IP: ${req.ip}`);
    console.log(`========================================\n`);

    // Set SSE headers
    res.setHeader("Content-Type", "text/event-stream");
    res.setHeader("Cache-Control", "no-cache");
    res.setHeader("Connection", "keep-alive");
    res.setHeader("X-Accel-Buffering", "no"); // Disable nginx buffering

    // Flush headers immediately
    res.flushHeaders();

    // Generate unique message ID
    const messageId = `msg_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`;
    let sequence = 0;
    console.log(`[SSE] Generated message ID: ${messageId}`);

    // Helper to send SSE events
    const sendEvent = (type: string, data: object) => {
      sequence++;
      const eventId = `${messageId}_${sequence}`;
      const payload = { message_id: messageId, ...data, timestamp: new Date().toISOString() };

      // Log each event for debugging
      if (type === "thinking") {
        console.log(`[SSE] Sending THINKING event #${sequence}: ${(data as { content?: string }).content}`);
      } else if (type === "token") {
        // Don't spam logs for every token, just show progress
        if (sequence % 10 === 0) {
          console.log(`[SSE] Token progress: ${sequence} events sent...`);
        }
      } else {
        console.log(`[SSE] Sending ${type.toUpperCase()} event #${sequence}`);
      }

      res.write(`event: ${type}\n`);
      res.write(`id: ${eventId}\n`);
      res.write(`data: ${JSON.stringify(payload)}\n\n`);
    };

    // Keep-alive interval (every 15 seconds)
    const keepAlive = setInterval(() => {
      res.write(": keep-alive\n\n");
    }, 15000);

    // Track if client disconnected
    let clientDisconnected = false;

    // Cleanup on client disconnect
    req.on("close", () => {
      clientDisconnected = true;
      clearInterval(keepAlive);
    });

    const simulation = conversationId.startsWith("zone_demo")
      ? simulateZoneSelection
      : simulateAgentResponse;

    simulation(
      (type, data) => {
        if (!clientDisconnected) {
          sendEvent(type, data);
        }
      },
      () => {
        clearInterval(keepAlive);
        if (!clientDisconnected) {
          res.end();
        }
      }
    );
  });

  // Health check endpoint
  app.get("/api/health", (_req: Request, res: Response) => {
    console.log("[Routes] Health endpoint hit");
    res.json({ status: "ok", timestamp: new Date().toISOString() });
  });

  console.log("[Routes] All API routes registered successfully");
  return httpServer;
}
