# Google Gmail Login Implementation PRD

## Document Info
- Owner: Backend + Frontend team
- Repos:
  - Backend: `/Users/ansh/Desktop/floramind/plant_genie_backend`
  - Frontend: `/Users/ansh/Desktop/floramind/PlantGenie`
- Status: Draft for implementation
- Priority: High

---

## 1) Goal
Implement production-ready Google (Gmail) sign-in for FloraMind so users can authenticate with one click, while preserving anonymous usage for first-time visitors.

Primary outcomes:
- Real Google OAuth login (no demo/local fake sign-in behavior).
- Stable post-login session/auth state in frontend.
- Secure backend-driven token/session handling.
- Clear logout behavior returning to guest UX.

---

## 2) Current State Summary

### Backend (`plant_genie_backend`)
- Google OAuth endpoints already exist in:
  - `app/api/routes/auth.py`
  - `app/services/auth_service.py`
- `/auth/me` and `/auth/usage` already support anonymous + authenticated flows.
- JWT/refresh infrastructure exists.
- Gap to verify/harden: OAuth state/session handling and callback token delivery strategy.

### Frontend (`PlantGenie`)
- Navbar currently has demo sign-in/sign-out fallback behavior.
- No dedicated `/auth/callback` and `/auth/error` pages/routes.
- `authApi.getMe()` exists and is used for auth checks.
- `credentials: include` already used in API calls.

---

## 3) Scope

### In Scope
- Google OAuth start + callback flow completion.
- Frontend real login trigger and callback handling.
- Auth state synchronization for navbar and protected nav items.
- Logout flow alignment.
- Security + config hardening for local and production.
- Automated tests for auth flow.

### Out of Scope
- Email/password auth implementation.
- Social providers other than Google.
- Full account settings/profile management.

---

## 4) Product Behavior

### Guest User
- Sees `Sign In`.
- Can use anonymous limited experience.
- Protected nav/actions remain hidden.

### Signed-In User
- After successful Google auth:
  - Protected nav/actions appear.
  - Authenticated usage limits/features apply.
- On logout:
  - Auth state resets to guest.
  - UI returns to guest mode.
  - Theme resets to light (current UX decision).

---

## 5) Architecture and Flow

```mermaid
flowchart LR
  userClick[UserClicksSignIn] --> feRedirect[FrontendRedirectsToBackendAuthGoogle]
  feRedirect --> beGoogleStart[BackendAuthGoogleStart]
  beGoogleStart --> googleConsent[GoogleConsent]
  googleConsent --> beCallback[BackendGoogleCallback]
  beCallback --> issueAuth[IssueAppAuthState]
  issueAuth --> feCallback[FrontendAuthCallbackRoute]
  feCallback --> meRequest[FrontendCallsAuthMe]
  meRequest --> signedInUI[SignedInUI]
```

Backend is the source of truth for OAuth validation and user identity.

---

## 6) Implementation Plan

## Phase A - Backend hardening

### A1. Validate OAuth state/session support
- Files:
  - `app/main.py`
  - `app/services/auth_service.py`
  - `app/api/routes/auth.py`
- Tasks:
  - Ensure OAuth state/nonce persistence is robust for callback validation.
  - Confirm middleware/config needed by Authlib flow is correctly wired.

### A2. Define callback contract
- Preferred:
  - Do not expose refresh token in URL query.
  - Redirect to frontend callback with minimal status only.
  - Keep sensitive auth in secure cookies and/or backend-issued token exchange endpoint.
- Files:
  - `app/api/routes/auth.py`
  - `app/schemas/auth.py`

### A3. Gmail constraint (optional policy)
- If product requires Gmail-only:
  - Enforce `@gmail.com` in callback identity validation.
  - Return clear auth error for non-Gmail Google accounts.

---

## Phase B - Frontend real login flow

### B1. Replace demo sign-in trigger
- File: `client/src/components/layout/Navbar.tsx`
- Tasks:
  - Replace local fake sign-in with redirect to backend Google auth endpoint.
  - Keep sign-out calling backend logout where applicable.

### B2. Add callback and error pages
- Files:
  - `client/src/App.tsx`
  - `client/src/pages/auth-callback.tsx` (new)
  - `client/src/pages/auth-error.tsx` (new)
- Tasks:
  - Add `/auth/callback` route:
    - show loading,
    - call `authApi.getMe()`,
    - update UI state,
    - redirect to `/`.
  - Add `/auth/error` route with retry CTA.

### B3. Auth state normalization
- Files:
  - `client/src/components/layout/Navbar.tsx`
  - `client/src/lib/api.ts`
  - optionally `client/src/hooks/use-plantgenie-api.ts`
- Tasks:
  - Use backend `/auth/me` as primary source.
  - Remove long-term dependence on demo auth localStorage.
  - Keep nav gating deterministic from backend auth state.

---

## Phase C - Security and config

### C1. Environment and redirect URIs
- Backend `.env` / config:
  - `GOOGLE_CLIENT_ID`
  - `GOOGLE_CLIENT_SECRET`
  - `GOOGLE_REDIRECT_URI`
  - `FRONTEND_URL`

### C2. CORS + cookie policy
- Ensure frontend origin is allowlisted with credentials.
- Ensure cookie policy supports local dev and production:
  - `HttpOnly`, `Secure` (prod), appropriate `SameSite`.

---

## 7) Testing Plan

## Backend tests
- File: `tests/test_api/test_auth.py`
- Add/extend:
  - Google auth start endpoint redirect behavior.
  - Callback success creates/links user correctly.
  - Callback error path redirects to frontend error route.
  - `/auth/me` authenticated vs anonymous correctness.
  - `/auth/logout` behavior.

## Frontend tests
- Add tests for:
  - Navbar guest vs signed-in rendering.
  - Callback route success transitions.
  - Error route rendering and retry behavior.
  - Logout restoring guest navigation.

---

## 8) Acceptance Criteria
- Clicking `Sign In` starts real Google OAuth flow.
- Successful Google callback results in signed-in navbar and authenticated `/auth/me`.
- No sensitive tokens are exposed in callback URL.
- Logout reliably returns to guest state.
- Anonymous mode still works before sign-in.
- All auth tests pass; no regression in existing chat/session features.

---

## 9) Rollout Strategy
- Step 1: Deploy backend hardening and callback contract.
- Step 2: Deploy frontend callback routes and navbar sign-in switch.
- Step 3: Enable production Google credentials and verify redirect URIs.
- Step 4: Monitor auth errors and callback failures; keep anonymous fallback available.

---

## 10) Risks and Mitigations
- OAuth callback mismatch risk:
  - Mitigate with strict env validation and startup checks.
- Cookie/CORS mismatch risk:
  - Mitigate with integration test in local + staging.
- Frontend stale auth UI risk:
  - Mitigate by re-fetching `/auth/me` on callback and navbar mount.

---

## 11) File Checklist (Expected Touchpoints)

### Backend
- `app/main.py`
- `app/api/routes/auth.py`
- `app/services/auth_service.py`
- `app/config.py`
- `tests/test_api/test_auth.py`

### Frontend
- `client/src/components/layout/Navbar.tsx`
- `client/src/App.tsx`
- `client/src/lib/api.ts`
- `client/src/pages/auth-callback.tsx` (new)
- `client/src/pages/auth-error.tsx` (new)

---

## 12) Go-Live Checklist (Copy-Paste)

Use this checklist before enabling Google login in production.

### Product and Policy Decisions
- [ ] Confirm account policy: Gmail-only vs any Google account.
- [ ] Confirm logout UX behavior (theme reset, guest fallback, landing page).
- [ ] Confirm callback error UX copy and retry flow.

### Google Cloud OAuth Setup
- [ ] Google Cloud project created for OAuth.
- [ ] OAuth consent screen configured.
- [ ] OAuth app in correct publishing mode (Testing/Production).
- [ ] Test users added if app is in Testing mode.
- [ ] OAuth credentials generated:
  - [ ] `GOOGLE_CLIENT_ID`
  - [ ] `GOOGLE_CLIENT_SECRET`
- [ ] Authorized redirect URIs configured exactly per environment:
  - [ ] local
  - [ ] staging
  - [ ] production

### Environment Configuration
- [ ] Backend env values set:
  - [ ] `GOOGLE_CLIENT_ID`
  - [ ] `GOOGLE_CLIENT_SECRET`
  - [ ] `GOOGLE_REDIRECT_URI`
  - [ ] `FRONTEND_URL`
- [ ] Frontend API base URL points to correct backend per env.
- [ ] CORS origin allowlist includes frontend origin(s) with credentials enabled.

### Security and Session Controls
- [ ] OAuth state/nonce validation verified in callback.
- [ ] No sensitive tokens leaked in query params in final flow.
- [ ] Cookie settings verified:
  - [ ] `HttpOnly`
  - [ ] `Secure` (prod)
  - [ ] correct `SameSite`
  - [ ] correct domain/path
- [ ] Refresh/logout behavior verified against backend contract.

### Functional QA (Manual)
- [ ] Guest lands in anonymous mode.
- [ ] Sign In triggers Google consent.
- [ ] Callback returns to app and user is signed in.
- [ ] Navbar/feature gating updates correctly post-login.
- [ ] Refresh keeps user signed in.
- [ ] Logout returns to guest state.
- [ ] Denied consent path goes to auth error screen.

### Automated Validation
- [ ] Backend auth tests pass (`google start`, `callback success/error`, `/me`, `logout`).
- [ ] Frontend auth route/state tests pass (`callback`, `error`, navbar gating).
- [ ] No auth-related regressions in chat/session flows.

### Deployment and Observability
- [ ] Staging smoke test completed.
- [ ] Production deploy checklist approved.
- [ ] Auth error logging/monitoring configured for callback failures.
- [ ] Rollback plan documented and tested.

