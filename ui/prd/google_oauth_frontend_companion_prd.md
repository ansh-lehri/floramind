# Google OAuth Frontend Companion PRD

## Purpose
This is the frontend-focused companion to the backend implementation PRD:

- Backend source PRD: `/Users/ansh/Desktop/floramind/plant_genie_backend/prd/google_oauth_login_implementation_prd.md`

Use this document for FE sprint planning only.

---

## Scope (Frontend Only)

### In Scope
- Replace demo sign-in behavior with real Google OAuth start flow.
- Add callback and error routes/pages.
- Normalize auth state from backend `/auth/me`.
- Ensure signed-in/guest navbar gating behavior is correct.
- Keep logout behavior aligned with backend state and UX defaults.

### Out of Scope
- Backend OAuth handshake logic.
- Token/session issuance implementation.
- Provider credential setup.

---

## Frontend Implementation Tasks

## 1) Navbar auth trigger and gating
- File: `client/src/components/layout/Navbar.tsx`
- Changes:
  - Replace local demo sign-in toggle with redirect to backend Google auth endpoint.
  - Keep signed-in-only nav actions (`Gallery`, `Care Guide`, `About`, `Settings`) gated by backend auth status.
  - Replace local-only logout with backend logout + auth refresh.

Acceptance:
- Guest sees `Sign In` only.
- Authenticated users see protected nav/actions.

---

## 2) Add auth callback and auth error pages
- Files:
  - `client/src/App.tsx`
  - `client/src/pages/auth-callback.tsx` (new)
  - `client/src/pages/auth-error.tsx` (new)

Changes:
- Route `/auth/callback`:
  - show loading UI,
  - call `authApi.getMe()`,
  - on success redirect to `/`,
  - on failure redirect to `/auth/error`.
- Route `/auth/error`:
  - show error summary,
  - include retry sign-in CTA.

Acceptance:
- OAuth callback always resolves to either signed-in home or explicit error screen.

---

## 3) Auth API helper alignment
- File: `client/src/lib/api.ts`
- Changes:
  - Add helpers for auth start/logout as needed by navbar/callback flow.
  - Ensure all relevant requests use `credentials: "include"`.

Acceptance:
- FE can consistently trigger auth start, check session (`/auth/me`), and logout.

---

## 4) Auth state lifecycle
- Files:
  - `client/src/components/layout/Navbar.tsx`
  - optional: `client/src/hooks/use-plantgenie-api.ts`

Changes:
- Use backend `/auth/me` as primary source of truth.
- Remove long-term dependency on demo localStorage signed-in simulation.
- Keep theme reset-on-logout behavior if product decision remains.

Acceptance:
- Auth state survives refresh via backend session/cookie.
- Logout reliably returns UI to guest state.

---

## 5) UX and edge cases
- Callback processing state should be explicit (spinner/message).
- Error page should support:
  - failed consent,
  - invalid callback,
  - session establishment failure.
- If backend temporarily unavailable, show recoverable message with retry.

---

## FE Test Checklist

## Manual QA
- Guest flow:
  - Home loads as guest.
  - Protected nav hidden.
- Sign-in flow:
  - `Sign In` starts Google OAuth redirect.
  - Callback returns to signed-in home.
- Logout flow:
  - Signed-in nav hidden again.
  - Guest state restored.
- Refresh behavior:
  - Signed-in user remains signed in after reload.

## Automated Tests (recommended)
- Navbar renders correct guest/signed-in states.
- Callback page handles success and failure paths.
- Logout action invalidates FE auth state.

---

## FE Deliverables
- Updated navbar auth behavior.
- New callback + error pages and route wiring.
- Updated API helpers.
- Passing FE tests for auth routes/state.

---

## Go-Live Checklist (Frontend Copy-Paste)

Use alongside backend checklist before enabling Google login.

### Frontend Readiness
- [ ] `Sign In` triggers backend Google OAuth start endpoint (no demo-only auth toggle).
- [ ] `/auth/callback` route implemented and tested.
- [ ] `/auth/error` route implemented with retry CTA.
- [ ] Navbar guest/signed-in gating driven by backend `/auth/me`.
- [ ] Logout path calls backend and resets frontend auth UI state.

### Environment Alignment
- [ ] Frontend API base URL points to correct backend per environment.
- [ ] Frontend callback/error routes match backend redirect contract.
- [ ] Local/staging/prod redirect targets confirmed with backend team.

### UX Validation
- [ ] Guest sees only guest-allowed nav/actions.
- [ ] Signed-in users see gated nav/actions.
- [ ] Refresh preserves signed-in state.
- [ ] Logout returns app to guest state and default theme behavior as intended.
- [ ] Auth error states are understandable and actionable.

### Frontend Test Pass
- [ ] Callback success path test passes.
- [ ] Callback error path test passes.
- [ ] Navbar auth gating tests pass.
- [ ] Logout state reset test passes.

