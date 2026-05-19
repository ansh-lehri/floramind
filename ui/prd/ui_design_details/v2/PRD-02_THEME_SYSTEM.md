# PRD-02 — Theme System

> **Sequence:** 2 of 8 · **Risk:** Low · **Scope:** CSS + Navbar only
> **Depends on:** PRD-01 (types exist) · **Blocks:** Nothing (all subsequent PRDs inherit themes automatically)

## Why

The current codebase uses shadcn's default light theme via CSS variables in `index.css`. We need three theme variants — Light (default, calm botanical), Dark (night/OLED), Warm (earthy). Since shadcn already uses `hsl()` CSS variables, this is a variable-swap, not a rewrite. All existing and future components automatically inherit the active theme.

## What Changes

### File: `client/src/index.css`

The file currently defines `:root` and `.dark` variable sets (standard shadcn). We need to:

**1. Rename `:root` to `[data-theme="light"]` and make `:root` point to light by default.**

**2. Add `[data-theme="dark"]` and `[data-theme="warm"]` variable sets.**

The existing variables follow shadcn convention (`--background`, `--foreground`, `--primary`, `--card`, `--border`, etc.). Keep all variable NAMES identical — only change VALUES per theme.

**Light theme** (default — matches current app + the screenshot Ansh shared):
- Background: warm off-white (`#F5F2EE` → hsl equivalent)
- Cards: white
- Primary: `#2D6A4F` (the existing forest green)
- Text: near-black
- Borders: soft grey-green

**Dark theme:**
- Background: deep forest (`#0D1F17`)
- Cards: dark green (`#132A1E`)
- Primary: same `#2D6A4F`
- Text: light green-white
- Borders: muted green

**Warm theme:**
- Background: cream (`#FFFCF8`)
- Cards: warm white
- Primary: sage green (`#5E7A56`)
- Text: warm brown
- Borders: beige

**3. Ensure `body` and `html` have `transition: background-color 0.3s, color 0.3s` for smooth switching.**

### File: `client/src/components/layout/Navbar.tsx`

**4. Add a theme toggle button** to the right side of the navbar (before the Sign In button).

Implementation:
- Three small circular swatches (light/dark/warm) in a row
- Clicking sets `document.documentElement.setAttribute('data-theme', theme)`
- Store preference in `localStorage` so it persists
- Read from `localStorage` on mount, default to `'light'`

The toggle should be compact — three colored circles (white, dark-green, cream) with the active one having a ring/border highlight. Use a simple `useState` + `useEffect` pattern, no external library needed.

```tsx
// Inside Navbar, add:
const [theme, setTheme] = useState<string>(() => {
  if (typeof window !== 'undefined') {
    return localStorage.getItem('floramind-theme') || 'light';
  }
  return 'light';
});

useEffect(() => {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('floramind-theme', theme);
}, [theme]);
```

Visual: three small circles (14px), inline, with subtle border on the active one.

### File: `client/src/main.tsx`

**5. On app mount**, read theme from localStorage and set `data-theme` attribute immediately (before React renders) to prevent flash-of-wrong-theme:

```tsx
// Before ReactDOM.createRoot:
const savedTheme = localStorage.getItem('floramind-theme') || 'light';
document.documentElement.setAttribute('data-theme', savedTheme);
```

## Critical Constraints

- Do NOT use `next-themes` package (it's in package.json but causes SSR issues). Use plain `data-theme` attribute approach.
- Do NOT change any component classNames. The theme works entirely through CSS variable overrides.
- The `--primary` hue stays in the green family across all three themes.
- `bg-background`, `text-foreground`, `bg-card`, `border-border` — all existing Tailwind/shadcn utility classes continue to work because they reference the CSS variables.

## Verification

- [ ] App loads in light theme by default (warm off-white, not pure white)
- [ ] Clicking dark swatch switches to dark theme, all text readable
- [ ] Clicking warm swatch switches to warm theme
- [ ] Refreshing page preserves the selected theme
- [ ] Chat interface, plant cards, room photo area — all respect the theme
- [ ] No flash of wrong theme on page load
- [ ] `npm run check` passes
