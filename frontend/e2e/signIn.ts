import { createHmac } from "node:crypto";
import type { Page } from "@playwright/test";

// What the e2e API server (backend/tests/e2e_server.py) is configured to accept.
const SECRET = "ebb-e2e-secret-ebb-e2e-secret-0001";
const ISSUER = "http://localhost:54321/auth/v1";
const USER = "00000000-0000-0000-0000-000000000001";
const EMAIL = "learner@example.com";
// Mirror frontend/lib/auth.ts.
const STORAGE_KEY = "ebb-auth";
const REMEMBER_KEY = "ebb-remember";

const b64 = (value: object | Buffer) =>
  (Buffer.isBuffer(value) ? value : Buffer.from(JSON.stringify(value))).toString("base64url");

/** An HS256 token like Supabase's, signed with the e2e server's secret. */
function mintToken(exp: number): string {
  const head = b64({ alg: "HS256", typ: "JWT" });
  const body = b64({
    sub: USER,
    email: EMAIL,
    aud: "authenticated",
    iss: ISSUER,
    role: "authenticated",
    iat: exp - 86400,
    exp,
    // Set by Supabase, not the user: what makes the e2e learner an admin.
    app_metadata: { provider: "google", providers: ["google"] },
  });
  const sig = createHmac("sha256", SECRET).update(`${head}.${body}`).digest();
  return `${head}.${body}.${b64(sig)}`;
}

/**
 * Sign in without Google: before any page script runs, store a Supabase session the client
 * accepts as it is (not expired, so it makes no network call) and mark "Remember me".
 */
export async function signIn(page: Page): Promise<void> {
  const expiresAt = Math.floor(Date.now() / 1000) + 86400;
  const session = {
    access_token: mintToken(expiresAt),
    refresh_token: "e2e",
    expires_at: expiresAt,
    expires_in: 86400,
    token_type: "bearer",
    user: { id: USER, email: EMAIL },
  };
  await page.addInitScript(
    ([key, remember, value]) => {
      localStorage.setItem(key, value);
      localStorage.setItem(remember, "true");
    },
    [STORAGE_KEY, REMEMBER_KEY, JSON.stringify(session)],
  );
}
