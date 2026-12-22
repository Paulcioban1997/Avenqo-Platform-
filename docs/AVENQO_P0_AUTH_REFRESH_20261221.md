# P0 — Sandbox session renewal incident (2026-12-21)

Scope: AVENQO Sandbox only, baseline `e853dbde09aa9c3be5c3816d1e3a690e20b89721`. Do not merge the commercial PR or alter a tenant, password, MFA, RLS, data, or environment secret as part of this fix.

## Observed evidence

- Railway: between 11:46 and 11:48 Montreal time (16:46–16:48 UTC), 60 HTTP 401 responses from POST /api/v1/auth/refresh. Subsequent 10 login attempts in the reviewed range returned HTTP 200, with /auth/me 200 at 11:54 and 11:58. Later refreshes at 12:39, 13:03, 14:29 returned 200. The anonymized logs cannot establish which tenant performed these requests.
- Render: instances resumed several times, with successful Next.js readiness messages. No authentication error was returned by the available Render application logs; request log query returned no entries. Both Railway API and Render web serve the same baseline SHA.
- Code: the browser cleared the single-flight promise after each terminal refresh rejection, permitting staggered 401s to renew repeatedly. Middleware could also rotate a stale cookie in front of /api/auth/login, /api/auth/me or /api/auth/logout. The backend rotates refresh tokens on successful renewal, making redundant rotations unsafe. These concrete defects reproduce the observed class of incident, but do not prove the initial reason the user's specific session token became invalid.

## Changes

- Only protected page navigation may initiate middleware renewal; the auth API endpoints and expired-session login page never rotate a cookie via middleware.
- Browser refresh is single-flight, terminal rejects are latched until confirmed login or successful identity check; late 401s after renewal replay only once using the new session. Expiration notification emitted once per session. Temporary refresh outages return a retryable backend error with short retry suppression, rather than falsely reporting expired credentials.
- Successful login resets browser recovery state. No change to backend authentication, JWT validation, permissions, MFA, session TTLs or existing credentials.

## Test evidence

Isolated Node 24 harness executed the real old/new API-request control flow with synthetic fetch responses and a minimal NextResponse stand-in for routing. Baseline reproduction: 10 staggered 401s -> 10 attempts; middleware renewed before login. Patched: 10 staggered 401s -> 1 attempt and 1 expiration event; new login reset; late 401 after success -> one renewal; transient 503 -> backend error and no expiration; five auth/recovery paths bypass middleware rotation; protected page still renews. No real credentials were used. Framework-level Vitest regressions are in the existing session/proxy suites and must pass CI before publication. This isolated harness is not an E2E authentication or production-like build.

## Release gate

Dedicated Sandbox-only PR, no commercial changes. Verify CI terminal results, deploy only the isolated hotfix by normal Sandbox procedure, then confirm real authorized Produits_Ero sign-in and protected identity/retail access without a refresh-401 storm. No production actions. No claim of `Produits_Ero resolved` until tenant-specific user confirmation. Rollback remains the untouched baseline above.
