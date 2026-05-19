# FloraMind UI Change Spec
**For Claude Code — read this entire document before touching any file.**

---

## ⚠️ DO NOT TOUCH — Absolute boundaries

These files and concerns must not be modified under any circumstances:

- `server/` — entire directory, all files
- `shared/schema.ts`
- `client/src/lib/api.ts` and `client/src/lib/api-config.ts`
- `client/src/lib/queryClient.ts`
- `client/src/hooks/use-plantgenie-api.ts`
- `client/src/hooks/use-streaming-chat.ts`
- All API calls, WebSocket logic, SSE streaming logic in `home.tsx`
- All state management logic in `home.tsx` (sessions, messages, streaming, analyzing states)
- Backend integration: `ensureConversation`, `createNewSession`, `handleSendMessage`, `handleStreamEvent`
- `drizzle.config.ts`, `package.json`, `vite.config.ts`, `tsconfig.json`

**Only change: presentational/UI layer — JSX markup, Tailwind classes, copy strings, SVG icons.**

---

## Stack reference (do not re-detect, use this)

- **Framework:** React + TypeScript (Vite)
- **Styling:** Tailwind CSS + shadcn/ui components
- **Key files to change:**
  - `client/src/components/layout/Navbar.tsx`
  - `client/src/components/plants/PlantCard.tsx`
  - `client/src/components/chat/ChatInterface.tsx`
  - `client/src/pages/home.tsx`
- **Mock data shape** (Plant interface in `client/src/lib/mock-data.ts`):
  ```ts
  interface Plant {
    id: string;
    name: string;
    scientificName: string;
    description: string;
    careLevel: "Easy" | "Medium" | "Hard";
    lightRequirement: "Low" | "Medium" | "High";
    waterRequirement: "Low" | "Medium" | "High";
    price: string;
    image: string;
  }
  ```

---

## Change 1 — Logo icon in Navbar.tsx

**File:** `client/src/components/layout/Navbar.tsx`

**What to change:** Replace the `<Leaf>` lucide icon with a custom Monstera SVG icon.

**Find this JSX block:**
```tsx
<div className="bg-primary/10 p-1.5 sm:p-2 rounded-full">
  <Leaf className="w-4 h-4 sm:w-5 sm:h-5 text-primary" />
</div>
```

**Replace with:**
```tsx
<div className="bg-primary w-8 h-8 sm:w-9 sm:h-9 rounded-lg flex items-center justify-center shrink-0">
  <svg width="20" height="20" viewBox="0 0 30 30" fill="none" xmlns="http://www.w3.org/2000/svg">
    {/* Left lobe */}
    <path d="M15 4C10 4 7 8 7 13C7 17 9 20 12 21L12 17C10 16 9 14 9 12C9 9 11 7 14 7L14 4Z" fill="#b7e4c7"/>
    {/* Right lobe */}
    <path d="M15 4C20 4 23 8 23 13C23 17 21 20 18 21L18 17C20 16 21 14 21 12C21 9 19 7 16 7L16 4Z" fill="#b7e4c7"/>
    {/* Stem */}
    <rect x="14" y="20" width="2" height="6" rx="1" fill="#b7e4c7"/>
    {/* Left hole (characteristic monstera fenestration) */}
    <ellipse cx="11.5" cy="14" rx="1.5" ry="2" fill="#2D6A4F"/>
    {/* Right hole */}
    <ellipse cx="18.5" cy="14" rx="1.5" ry="2" fill="#2D6A4F"/>
  </svg>
</div>
```

**Also:** Remove `import { Leaf, Menu, X } from "lucide-react"` — replace with `import { Menu, X } from "lucide-react"` (Leaf no longer needed).

---

## Change 2 — Copy changes in Navbar.tsx

**File:** `client/src/components/layout/Navbar.tsx`

No text copy changes needed in Navbar itself — the name "FloraMind" stays as-is.

---

## Change 3 — Hero copy in home.tsx

**File:** `client/src/pages/home.tsx`

**Find:**
```tsx
<h1 className="text-2xl sm:text-3xl font-serif font-bold text-foreground">
  Your Design <span className="text-primary italic">Space</span>
</h1>
<p className="text-sm sm:text-base text-muted-foreground">
  Upload photos in the chat or drop them here to start a new design session.
</p>
```

**Replace with:**
```tsx
<h1 className="text-2xl sm:text-3xl font-serif font-bold text-foreground">
  Your Green <span className="text-primary italic">Space</span>
</h1>
<p className="text-sm sm:text-base text-muted-foreground">
  Share a photo of your space — Flora will find the right plants for it.
</p>
```

---

## Change 4 — Empty state copy in home.tsx

**File:** `client/src/pages/home.tsx`

**Find:**
```tsx
<h3 className="text-lg sm:text-xl font-serif font-semibold text-foreground">Start a New Session</h3>
<p className="text-sm sm:text-base text-muted-foreground mb-4 sm:mb-6 max-w-xs">
  Drop an image here or upload in chat to analyze a new room.
</p>
```

**Replace with:**
```tsx
<h3 className="text-lg sm:text-xl font-serif font-semibold text-foreground">Find Your Plants</h3>
<p className="text-sm sm:text-base text-muted-foreground mb-4 sm:mb-6 max-w-xs">
  Drop a photo of your space here, or upload it in the chat to get started.
</p>
```

---

## Change 5 — Replace placement dots with light condition badges in home.tsx

**File:** `client/src/pages/home.tsx`

**Find this block** (the two white dot overlays):
```tsx
{!isAnalyzing && (
  <>
     <motion.div
      initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 0.5 }}
      className="absolute top-[60%] left-[20%] w-4 h-4 bg-white rounded-full shadow-lg cursor-pointer z-20 animate-pulse hover:scale-125 transition-transform"
    >
      <div className="absolute -inset-4 bg-white/20 rounded-full" />
    </motion.div>
    <motion.div
      initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 0.7 }}
      className="absolute top-[55%] right-[20%] w-4 h-4 bg-white rounded-full shadow-lg cursor-pointer z-20 animate-pulse hover:scale-125 transition-transform"
    >
       <div className="absolute -inset-4 bg-white/20 rounded-full" />
    </motion.div>
  </>
)}
```

**Replace with:**
```tsx
{!isAnalyzing && (
  <>
    <motion.div
      initial={{ scale: 0, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ delay: 0.5 }}
      className="absolute top-[38%] left-[8%] z-20 flex items-center gap-1.5 bg-amber-50/95 border border-amber-200/60 rounded-full px-2.5 py-1 shadow-sm"
    >
      <span className="w-2 h-2 rounded-full bg-amber-400 shrink-0" />
      <span className="text-[10px] font-medium text-amber-800 whitespace-nowrap">Bright indirect</span>
    </motion.div>
    <motion.div
      initial={{ scale: 0, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ delay: 0.7 }}
      className="absolute top-[32%] right-[6%] z-20 flex items-center gap-1.5 bg-green-50/95 border border-green-200/60 rounded-full px-2.5 py-1 shadow-sm"
    >
      <span className="w-2 h-2 rounded-full bg-green-500 shrink-0" />
      <span className="text-[10px] font-medium text-green-800 whitespace-nowrap">Low light</span>
    </motion.div>
  </>
)}
```

---

## Change 6 — "Recommended for this View" section title in home.tsx

**File:** `client/src/pages/home.tsx`

There are **two instances** of this — one in the mobile block and one in the desktop block. Change both.

**Find (both instances):**
```tsx
<h3 className="font-serif font-bold text-base sm:text-lg">Recommended for this View</h3>
```
**Replace with:**
```tsx
<h3 className="font-serif font-bold text-base sm:text-lg">Plants for This Space</h3>
```

**Find (both instances):**
```tsx
{activeSession.recommendations.length} Matches
```
**Replace with:**
```tsx
{activeSession.recommendations.length} Plants Found
```

---

## Change 7 — Mobile navigation: replace FloatingChatButton with tab bar

**File:** `client/src/pages/home.tsx`

**Context:** Currently on mobile, chat is toggled via a floating button (`FloatingChatButton`). We want a proper two-tab bar instead: "My Space" and "Chat" — similar to what's shown on desktop but as a mobile tab switcher at the top.

### 7a. Add a mobile tab bar below the Navbar

**Find the `<main>` opening tag:**
```tsx
<main className="flex-1 container mx-auto px-3 sm:px-4 md:px-6 py-4 sm:py-6 flex flex-col md:grid md:grid-cols-12 gap-3 sm:gap-4 md:gap-6 overflow-hidden h-full pb-4 sm:pb-6">
```

**Replace with:**
```tsx
{/* Mobile Tab Bar — only visible on mobile */}
<div className="md:hidden flex border-b border-border bg-background shrink-0">
  <button
    className={`flex-1 flex items-center justify-center gap-2 py-3 text-sm font-medium transition-colors border-b-2 ${
      !showMobileChat
        ? "border-primary text-primary"
        : "border-transparent text-muted-foreground"
    }`}
    onClick={() => setShowMobileChat(false)}
  >
    <svg width="16" height="16" viewBox="0 0 30 30" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M15 4C10 4 7 8 7 13C7 17 9 20 12 21L12 17C10 16 9 14 9 12C9 9 11 7 14 7L14 4Z" fill="currentColor"/>
      <path d="M15 4C20 4 23 8 23 13C23 17 21 20 18 21L18 17C20 16 21 14 21 12C21 9 19 7 16 7L16 4Z" fill="currentColor"/>
      <rect x="14" y="20" width="2" height="6" rx="1" fill="currentColor"/>
      <ellipse cx="11.5" cy="14" rx="1.5" ry="2" fill={!showMobileChat ? "#2D6A4F" : "transparent"}/>
      <ellipse cx="18.5" cy="14" rx="1.5" ry="2" fill={!showMobileChat ? "#2D6A4F" : "transparent"}/>
    </svg>
    My Space
  </button>
  <button
    className={`flex-1 flex items-center justify-center gap-2 py-3 text-sm font-medium transition-colors border-b-2 relative ${
      showMobileChat
        ? "border-primary text-primary"
        : "border-transparent text-muted-foreground"
    }`}
    onClick={() => { setShowMobileChat(true); setHasNewMessage(false); }}
  >
    <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
    </svg>
    Chat
    {hasNewMessage && !showMobileChat && (
      <span className="absolute top-2 right-6 w-2 h-2 bg-red-500 rounded-full animate-pulse" />
    )}
  </button>
</div>

<main className="flex-1 container mx-auto px-3 sm:px-4 md:px-6 py-4 sm:py-6 flex flex-col md:grid md:grid-cols-12 gap-3 sm:gap-4 md:gap-6 overflow-hidden h-full pb-4 sm:pb-6">
```

### 7b. On mobile, show only the active tab content

In the left column div, find:
```tsx
<div className="md:col-span-7 lg:col-span-8 flex flex-col gap-3 sm:gap-4 h-full overflow-y-auto">
```

Replace with:
```tsx
<div className={`md:col-span-7 lg:col-span-8 flex flex-col gap-3 sm:gap-4 h-full overflow-y-auto ${showMobileChat ? "hidden md:flex" : "flex"}`}>
```

### 7c. Make the mobile inline chat block always fill the screen when visible

Find the mobile chat block inside `{showMobileChat && (`:
```tsx
{showMobileChat && (
  <div className="md:hidden bg-background/95 backdrop-blur-sm border-t border-border p-3 sm:p-4 shrink-0">
    <div className="h-[340px] sm:h-[380px]">
      <ChatInterface
```

Replace with:
```tsx
{showMobileChat && (
  <div className="md:hidden flex flex-col h-full">
    <ChatInterface
```
And close it with one `</div>` (remove the inner `<div className="h-[340px]...">` wrapper entirely — ChatInterface already handles its own height with `h-full`).

### 7d. Make right column (desktop chat) also respond to tab state

Find:
```tsx
<div className="hidden md:block md:col-span-5 lg:col-span-4 h-full overflow-hidden">
```

This stays exactly as-is — desktop always shows chat sidebar. No change needed here.

### 7e. Remove the FloatingChatButton from the JSX

**Find and remove entirely:**
```tsx
{/* Mobile: Floating Chat Button - toggles inline chat */}
<FloatingChatButton
  onClick={() => {
    setShowMobileChat(prev => !prev);
    setHasNewMessage(false);
  }}
  hasNewMessage={hasNewMessage}
  isOpen={showMobileChat}
/>
```

Also remove the import:
```tsx
import { FloatingChatButton } from "@/components/ui/FloatingChatButton";
```

---

## Change 8 — Mini room preview strip in chat tab (mobile)

**File:** `client/src/pages/home.tsx`

When the user switches to the Chat tab on mobile, show a compact strip at the top of the chat showing the active room image (if any). This gives spatial context to Flora's responses.

**Find the right column desktop chat section:**
```tsx
{/* Right Column: Desktop Chat Feed - Hidden on mobile */}
<div className="hidden md:block md:col-span-5 lg:col-span-4 h-full overflow-hidden">
  <ChatInterface
```

**Before this div, add the mobile chat view (which replaces the showMobileChat block we modified in 7c):**

The mobile chat content (when `showMobileChat` is true) should be:
```tsx
{/* Mobile: Chat tab content */}
{showMobileChat && (
  <div className="md:hidden flex flex-col h-full overflow-hidden col-span-full">
    {/* Mini room preview strip — only if there's an active session */}
    {activeSession && (
      <div className="shrink-0 border-b border-border bg-background">
        <div
          className="relative h-14 overflow-hidden cursor-pointer"
          onClick={() => setShowMobileChat(false)}
        >
          <img
            src={activeSession.image}
            alt="Active space"
            className="w-full h-full object-cover opacity-80"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-black/40 to-transparent flex items-center px-3 gap-2">
            <div className="w-2 h-2 rounded-full bg-primary animate-pulse shrink-0" />
            <span className="text-white text-xs font-medium">Placement preview · active</span>
          </div>
          <div className="absolute right-3 top-1/2 -translate-y-1/2 flex items-center gap-1 text-white/80 text-[10px]">
            View in My Space
            <svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M7 17L17 7M7 7h10v10"/>
            </svg>
          </div>
        </div>
      </div>
    )}
    <ChatInterface
      messages={messages}
      onSendMessage={handleSendMessage}
      onFileUpload={handleFileUpload}
      onClearPendingImage={clearPendingImage}
      pendingImagePreview={pendingImage?.preview}
      onSessionSelect={handleSessionSelect}
      activeSessionId={activeSessionId}
      analyzing={isAnalyzing}
      disabled={isRateLimited}
      disabledMessage="Sign up to continue chatting"
      className="flex-1 rounded-none border-0 shadow-none"
      streamingPhase={streamingPhase}
      streamingContent={streamingPhase === "thinking" ? thinkingContent : accumulatedTokens}
    />
  </div>
)}
```

**Important:** Remove the OLD mobile chat block that was previously inside the left column (the one wrapped inside `activeSession` check). The mobile chat is now a sibling of both columns, not nested inside the room view.

---

## Change 9 — Flora's subtitle in ChatInterface.tsx

**File:** `client/src/components/chat/ChatInterface.tsx`

**Find:**
```tsx
<p className="text-[10px] sm:text-xs text-muted-foreground">AI Design Expert</p>
```

**Replace with:**
```tsx
<p className="text-[10px] sm:text-xs text-muted-foreground">Plant Expert</p>
```

---

## Change 10 — "Recommendation Summary" card in ChatInterface.tsx

**File:** `client/src/components/chat/ChatInterface.tsx`

**Find:**
```tsx
<span className="text-[10px] sm:text-xs font-medium text-muted-foreground">Recommendation Summary</span>
```

**Replace with:**
```tsx
<span className="text-[10px] sm:text-xs font-medium text-muted-foreground">Your Plant Matches</span>
```

**Find (the per-plant list items inside the recommendation summary):**
```tsx
{msg.recommendations.map((plant, idx) => (
  <div key={plant.id} className="flex items-center gap-1">
    <span className="w-1 h-1 sm:w-1.5 sm:h-1.5 bg-primary/60 rounded-full shrink-0"></span>
    <span className="font-medium text-foreground truncate">{plant.name}</span>
    <span className="text-muted-foreground/70 hidden sm:inline">— {plant.careLevel} Care</span>
  </div>
))}
```

**Replace with (adds light requirement and colored care dot):**
```tsx
{msg.recommendations.map((plant) => (
  <div key={plant.id} className="flex items-center gap-1.5">
    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${
      plant.careLevel === "Easy" ? "bg-green-500" :
      plant.careLevel === "Medium" ? "bg-amber-500" : "bg-red-500"
    }`} />
    <span className="font-medium text-foreground truncate">{plant.name}</span>
    <span className="text-muted-foreground/70 hidden sm:inline">
      · {plant.lightRequirement} light · {plant.careLevel} care
    </span>
  </div>
))}
```

**Find (the "Currently viewing" / "View Details" link at the bottom of the reco card):**
```tsx
<div className={`mt-1.5 sm:mt-2 text-[10px] sm:text-xs font-medium flex items-center ${
  msg.sessionId === activeSessionId ? "text-primary/70" : "text-primary"
}`}>
  {msg.sessionId === activeSessionId ? (
    <>Currently viewing</>
  ) : (
    <>View Details in Main Panel <ArrowUpRight className="w-3 h-3 ml-1" /></>
  )}
</div>
```

**Replace with:**
```tsx
<div className={`mt-1.5 sm:mt-2 text-[10px] sm:text-xs font-medium flex items-center ${
  msg.sessionId === activeSessionId ? "text-primary/70" : "text-primary"
}`}>
  {msg.sessionId === activeSessionId ? (
    <>View all in My Space <ArrowUpRight className="w-3 h-3 ml-1" /></>
  ) : (
    <>View in My Space <ArrowUpRight className="w-3 h-3 ml-1" /></>
  )}
</div>
```

---

## Change 11 — PlantCard.tsx: reorder fields + CTA text + layout

**File:** `client/src/components/plants/PlantCard.tsx`

**Objective:** Move price to the bottom, put light + water tags before description, change CTA from "Add to Design" to "Save Plant", and remove the `Plus` icon from the button.

**Replace the entire `CardContent` + `CardFooter` section:**

**Find:**
```tsx
<CardContent className="p-3 sm:p-4 md:p-5 flex-grow">
  <div className="flex justify-between items-start mb-1 sm:mb-2">
    <div className="min-w-0 flex-1 mr-2">
      <h3 className="font-serif text-base sm:text-lg md:text-xl font-bold text-foreground truncate">{plant.name}</h3>
      <p className="text-xs sm:text-sm text-muted-foreground italic truncate">{plant.scientificName}</p>
    </div>
    <span className="font-bold text-sm sm:text-base md:text-lg text-primary shrink-0">{plant.price}</span>
  </div>

  <p className="text-xs sm:text-sm text-muted-foreground mb-2 sm:mb-3 line-clamp-2 leading-snug overflow-hidden flex-shrink-0">
    {plant.description}
  </p>

  <div className="flex gap-2 sm:gap-4 text-[10px] sm:text-xs text-muted-foreground">
    <div className="flex items-center gap-1">
      <Sun className="w-3 h-3 sm:w-3.5 sm:h-3.5 text-orange-400" />
      <span className="truncate">{plant.lightRequirement}</span>
    </div>
    <div className="flex items-center gap-1">
      <Droplets className="w-3 h-3 sm:w-3.5 sm:h-3.5 text-blue-400" />
      <span className="truncate">{plant.waterRequirement}</span>
    </div>
  </div>
</CardContent>

<CardFooter className="p-3 sm:p-4 md:p-5 pt-0 flex-shrink-0">
  <Button className="w-full rounded-lg sm:rounded-xl bg-primary hover:bg-primary/90 h-8 sm:h-9 md:h-10 font-medium text-xs sm:text-sm">
    <Plus className="w-3 h-3 sm:w-4 sm:h-4 mr-1 sm:mr-2" /> Add to Design
  </Button>
</CardFooter>
```

**Replace with:**
```tsx
<CardContent className="p-3 sm:p-4 md:p-5 flex-grow flex flex-col">
  {/* Name + scientific name */}
  <div className="mb-2">
    <h3 className="font-serif text-base sm:text-lg md:text-xl font-bold text-foreground truncate">{plant.name}</h3>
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

  {/* Description */}
  <p className="text-xs sm:text-sm text-muted-foreground line-clamp-2 leading-snug flex-1">
    {plant.description}
  </p>
</CardContent>

<CardFooter className="p-3 sm:p-4 md:p-5 pt-0 flex-shrink-0 flex items-center justify-between gap-2">
  <span className="text-sm sm:text-base font-semibold text-muted-foreground shrink-0">{plant.price}</span>
  <Button className="rounded-lg sm:rounded-xl bg-primary hover:bg-primary/90 h-8 sm:h-9 font-medium text-xs sm:text-sm px-3 sm:px-4">
    Save Plant
  </Button>
</CardFooter>
```

**Also update imports** — remove `Plus` from lucide import since it's no longer used:
```tsx
import { Droplets, Sun } from "lucide-react";
```

---

## Change 12 — Mobile recommendations section title

**File:** `client/src/pages/home.tsx`

The recommendations section below the room image on mobile also has a "Recommended for this View" title. This is covered by Change 6 above — ensure both the mobile and desktop instances are changed.

---

## Summary of all string replacements (quick reference)

| Location | Find | Replace |
|---|---|---|
| `home.tsx` | `Your Design` | `Your Green` |
| `home.tsx` | `start a new design session` | `find the right plants for it` |
| `home.tsx` | `Start a New Session` | `Find Your Plants` |
| `home.tsx` | `Drop an image here or upload in chat to analyze a new room.` | `Drop a photo of your space here, or upload it in the chat to get started.` |
| `home.tsx` (×2) | `Recommended for this View` | `Plants for This Space` |
| `home.tsx` (×2) | `Matches` (in the badge) | `Plants Found` |
| `ChatInterface.tsx` | `AI Design Expert` | `Plant Expert` |
| `ChatInterface.tsx` | `Recommendation Summary` | `Your Plant Matches` |
| `ChatInterface.tsx` | `Currently viewing` | `View all in My Space` |
| `PlantCard.tsx` | `Add to Design` | `Save Plant` |

---

## Execution order (do changes in this order to avoid conflicts)

1. **Change 1** — Navbar logo icon (isolated, no risk)
2. **Changes 3 + 4** — Hero copy (pure text, no risk)
3. **Change 9** — Flora subtitle (one line)
4. **Change 10** — Recommendation Summary card copy + plant list
5. **Change 11** — PlantCard layout (self-contained component)
6. **Change 5** — Replace placement dots with light badges
7. **Change 6** — Section titles + badge copy
8. **Change 8** — Mini room preview strip (add new JSX, no removal)
9. **Change 7** — Mobile tab bar + remove FloatingChatButton (largest change, do last)

---

## Verification checklist (after all changes)

- [ ] App compiles without TypeScript errors
- [ ] Navbar shows Monstera SVG icon (not Leaf icon)
- [ ] Hero reads "Your Green Space"
- [ ] Subtitle reads "Share a photo of your space — Flora will find the right plants for it."
- [ ] Room image shows light condition badges ("Bright indirect", "Low light") not white dots
- [ ] Section title reads "Plants for This Space" with "X Plants Found" badge
- [ ] PlantCard shows light/water tags above description, price + "Save Plant" at bottom
- [ ] Flora subtitle reads "Plant Expert" not "AI Design Expert"
- [ ] Chat recommendation card title reads "Your Plant Matches"
- [ ] Plant list in chat shows light requirement and colored care dot
- [ ] Mobile shows tab bar with "My Space" and "Chat" tabs
- [ ] Floating chat button no longer exists
- [ ] When on Chat tab mobile, active room shows as mini strip at top (if session exists)
- [ ] Desktop layout unchanged (chat sidebar still on right)
- [ ] All backend/API/streaming logic untouched
- [ ] No TypeScript errors in any modified file