# Google sign-in and Fitbit authorization

Trajectory has one local owner. Google OpenID Connect verifies the owner before the API serves Personal records. A second, optional consent step authorizes read-only activity, sleep and weight through Google Health. Both steps use one Google Web client. After consent, use [Sync Fitbit](GOOGLE_HEALTH.md) to import on demand. There are no app passwords, registration or background jobs.

## Configure once

1. Follow [Google Health setup](https://developers.google.com/health/setup) in a dedicated development project. Enable the Google Health API. In Google Auth Platform configure branding, choose External and Testing, and add the personal Google account used for Fitbit as a test user.
2. In Data Access include openid, email and the two [Google Health scopes](https://developers.google.com/health/scopes) below. Leave write permissions off. Google may require additional review for restricted permissions. Testing grants may expire and require renewed consent.
3. Create a **Web application** client under [Clients](https://console.cloud.google.com/auth/clients). Add this exact authorized redirect URI for the default Dashboard port.

```text
http://127.0.0.1:5173/api/v1/google/callback
```

Use the actual DASHBOARD_PORT if changed. Do not substitute localhost, the API port or a trailing slash. Download the client JSON outside the repository. Never paste its contents into chat or issue reports.

4. From the project root run the following. The first command preserves existing database credentials. The second asks for the JSON file path and the owner's Google email. It writes the settings to the ignored .env and generates a separate encryption key. It preserves an existing key on reruns.

```powershell
python scripts/setup.py
python scripts/configure_google.py
docker compose up -d --build --wait
```

5. Open [Trajectory](http://127.0.0.1:5173) and switch Demo to **Personal**. Choose **Sign in with Google**. Verify the owner email matches the Google account's primary email. First login pins the verified Google subject to this local installation. A different account cannot take over the existing profile.
6. Choose **Connect Fitbit** to request offline access. Check which permissions appear after the redirect. Existing connections can use **Review permissions** to add weight. Keep activity and sleep checked if you want to sync all three. No reading is imported by signing in or connecting.

| Capability | Requested scope |
| --- | --- |
| Activity | https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly |
| Sleep | https://www.googleapis.com/auth/googlehealth.sleep.readonly |
| Weight | https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly |

## Session and storage

- **Sign out** clears the local session. It leaves Google consent and stored records intact. **Revoke access** asks Google to revoke the refresh token and removes the local grant after confirmation. This may affect other grants in the same Google project. If confirmation fails, check [Google account connections](https://myaccount.google.com/connections).
- The backend verifies Google's signature, issuer, audience, expiry, nonce and verified owner email. Authorization uses a one-time, browser-bound state and S256 PKCE. Only the server exchanges authorization codes. See [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect) and [server flow](https://developers.google.com/identity/protocols/oauth2/web-server).
- One local API process keeps a single active session for up to eight hours. Login attempts expire after ten minutes. A restart or new login invalidates earlier sessions. Cookies are HttpOnly and SameSite Lax. Use loopback HTTP on a trusted local machine only. Do not expose these services publicly. Browser cookies are shared across ports on the same host.
- The API encrypts the pinned subject and optional refresh token in the google_account Docker volume. Keep .env private and backed up separately. Losing GOOGLE_TOKEN_KEY prevents decryption. Never remove volumes as a configuration fix. Keep the client dedicated to this owner. The application does not currently support transferring ownership.
- Without configuration, Personal remains locked and Demo is available. For local API testing, sign in on the Dashboard and open [Swagger](http://127.0.0.1:8000/docs) in the same browser using 127.0.0.1. The session cookie also applies to the direct API. Do not share browser network traces or callback URLs.
