# FloraMind Design System

This document outlines the visual design language for FloraMind, an AI-powered plant recommendation platform.

## 1. Color Palette

### Primary Colors
Deep, earthy greens representing nature and growth.

| Token | Color Value (HSL) | Hex (Approx) | Usage |
|-------|-------------------|--------------|-------|
| **Primary** | `150 40% 30%` | `#2E6B4B` | Main actions, active states, brand elements |
| **Primary Foreground** | `40 20% 97%` | `#F9F7F2` | Text on primary backgrounds |
| **Secondary** | `140 20% 90%` | `#E0ECE5` | Secondary buttons, backgrounds, accents |
| **Secondary Foreground** | `150 40% 25%` | `#26593E` | Text on secondary backgrounds |

### Neutral & Backgrounds
Soft creams and warm greys to create an organic, inviting atmosphere.

| Token | Color Value (HSL) | Hex (Approx) | Usage |
|-------|-------------------|--------------|-------|
| **Background** | `40 20% 97%` | `#F9F7F2` | Main page background |
| **Foreground** | `150 10% 20%` | `#2E3833` | Primary text color |
| **Card** | `40 20% 99%` | `#FAF9F7` | Component backgrounds |
| **Muted** | `40 10% 92%` | `#EBE9E4` | Disabled states, subtle text |
| **Border** | `150 10% 85%` | `#D6DBD8` | Dividers, inputs, borders |

### Semantic Colors
| Token | Color Value (HSL) | Usage |
|-------|-------------------|-------|
| **Accent** | `30 40% 90%` | Highlights, special features (Terra Cotta tint) |
| **Destructive** | `0 60% 60%` | Error states, delete actions |
| **Ring** | `150 40% 30%` | Focus states |

---

## 2. Typography

We use a pairing of a classic serif for headings and a modern sans-serif for UI elements to balance elegance with readability.

### Headings (Serif)
**Font Family**: `Lora`, serif

| Level | Size | Weight | Usage |
|-------|------|--------|-------|
| H1 | `text-4xl` / `text-5xl` | Bold (700) | Hero titles, major section headers |
| H2 | `text-2xl` | Bold (700) | Section headers |
| H3 | `text-xl` | Bold (700) | Card titles |

### Body & UI (Sans-Serif)
**Font Family**: `DM Sans`, sans-serif

| Style | Size | Weight | Usage |
|-------|------|--------|-------|
| Body | `text-base` | Regular (400) | Main content text |
| Small | `text-sm` | Regular (400) | Secondary text, chat messages |
| Label | `text-sm` | Medium (500) | Form labels, buttons |
| Tiny | `text-xs` | Medium (500) | Meta data, badges |

---

## 3. UI Components

### Buttons
*   **Primary**: Solid Primary color, rounded-xl radius. Hover brightness 90%.
*   **Secondary**: Solid Secondary color, rounded-xl radius.
*   **Outline**: Border only, rounded-xl radius. Used for file uploads and secondary actions.
*   **Icon**: Circular or rounded-xl, typically ghost or outline variant.

### Cards
*   **Appearance**: White/Card background with `backdrop-blur-sm` effect.
*   **Border**: 1px solid `border-border`.
*   **Shadow**: `shadow-md` on hover `shadow-xl`.
*   **Radius**: `rounded-2xl` or `rounded-3xl` for larger containers.

### Chat Interface
*   **User Message**: Primary background, rounded-2xl (top-right corner squared).
*   **System Message**: White background, border, rounded-2xl (top-left corner squared).
*   **Container**: Glassmorphism effect (`bg-card/50 backdrop-blur-sm`), border, shadow-lg.

### Inputs
*   **Style**: Rounded-xl, light border (`border-border/60`), white/transparent background.
*   **Focus**: Primary colored ring (`ring-primary/20`).

---

## 4. Layout & Spacing

*   **Grid System**: 12-column grid used for the main layout (8 cols for visualizer, 4 cols for chat on large screens).
*   **Spacing Scale**: Tailwind default spacing scale.
    *   Standard padding: `p-4` (1rem) or `p-6` (1.5rem).
    *   Gap: `gap-4` or `gap-6`.
*   **Radius**: Generous rounding (`0.75rem` / `12px` default) to maintain the organic feel.

## 5. Imagery & Icons

*   **Icons**: Lucide React icons. Thin strokes (default), typically paired with text or inside circular containers.
*   **Images**: Object-cover, typically with rounded corners matching the UI radius.
*   **Visualizer**: Large aspect-ratio container with interactive overlay dots.
