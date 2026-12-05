# Account login and private data

CVKA supports Google and LinkedIn OpenID Connect login. The backend verifies the provider's signed ID token and matching user-info subject, binds one-time OAuth state to a short-lived browser cookie, uses PKCE, and stores only a hash of each random session token. A verified email is saved when the provider supplies one; LinkedIn accounts can work without one. Browser sessions use an `HttpOnly`, `SameSite=Lax` cookie, marked `Secure` when `FRONTEND_BASE_URL` uses HTTPS.

## Production setup

Add these values to the repository-root `.env` used by Docker Compose, then restart the app:

```dotenv
FRONTEND_BASE_URL=https://cvka.221studio.pl
AUTH_ENABLED=true
GOOGLE_OAUTH_CLIENT_ID=
GOOGLE_OAUTH_CLIENT_SECRET=
LINKEDIN_OAUTH_CLIENT_ID=
LINKEDIN_OAUTH_CLIENT_SECRET=
```

Register these exact redirect URIs in the providers' developer consoles:

- Google: `https://cvka.221studio.pl/api/v1/auth/google/callback`
- LinkedIn: `https://cvka.221studio.pl/api/v1/auth/linkedin/callback`

The provider credentials are server-side secrets. Keep them out of source control and browser variables. The OAuth start page disables a provider until both its client ID and secret are configured. `AUTH_ENABLED` defaults to `true` in Docker Compose; set it to `false` only for a trusted local single-user development instance.

## Data ownership

Resumes, job descriptions, tailoring results, tracker records, preview claims and queue items are filtered by the signed-in account in the database layer. The background queue carries the same account scope while it processes each item. Database reset is scoped to the current account. Shared deployment settings are read-only to signed-in users, and the legacy shared ChatGPT-plan token endpoints are unavailable in multi-account mode.

Google and LinkedIn identities are kept separate, even when they return the same email address. A user signing in with the other provider starts a separate CVKA account; accounts are not automatically linked by email.

Rows that existed before account login have no verified owner and remain unassigned. They are not shown to newly registered accounts. Assign any existing production data to an account only through a deliberate, reviewed migration; never claim it automatically for the first person who signs in.

The database and uploaded files still rely on the server's storage protections for encryption at rest. Configure encrypted disks or encrypted managed database storage on the production host, restrict backups to operators, and use HTTPS at the reverse proxy.
