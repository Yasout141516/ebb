import { createClient, type SupabaseClient } from "@supabase/supabase-js";

export const REMEMBER_KEY = "ebb-remember";
export const STORAGE_KEY = "ebb-auth";

/** Whether to keep the session across browser restarts: yes unless "Remember me" was unticked. */
export function remembered(): boolean {
  try {
    return localStorage.getItem(REMEMBER_KEY) !== "false";
  } catch {
    return true;
  }
}

/**
 * Why sign-in can't work in this build, or null. Without the Supabase URL and key baked in,
 * creating the client would throw on every page; callers show this instead of calling supabase().
 */
export function signInSetupError(): string | null {
  if (!process.env.NEXT_PUBLIC_SUPABASE_URL) return "Sign-in isn't set up: SUPABASE_URL is not set.";
  if (!process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY) return "Sign-in isn't set up: SUPABASE_ANON_KEY is not set.";
  return null;
}

let client: SupabaseClient | null = null;
// The current access token, kept in memory so a closing page can read it without waiting.
let token: string | null = null;

/** The access token as last seen, or null: for the closing-tab request, which cannot await. */
export function currentToken(): string | null {
  return token;
}

/**
 * The page's one Supabase client, made on first use (the build inlines the two NEXT_PUBLIC_
 * values; nothing needs them until a page asks). Unticked "Remember me" keeps the session in
 * sessionStorage, so it ends with the tab or browser.
 */
export function supabase(): SupabaseClient {
  if (!client) {
    const made = createClient(
      process.env.NEXT_PUBLIC_SUPABASE_URL ?? "",
      process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "",
      {
        auth: {
          flowType: "pkce",
          persistSession: true,
          autoRefreshToken: true,
          detectSessionInUrl: true,
          storageKey: STORAGE_KEY,
          storage: remembered() ? localStorage : sessionStorage,
        },
      },
    );
    client = made;
    // Sign-in, refresh and sign-out all arrive here; the first call seeds the token.
    made.auth.onAuthStateChange((_event, session) => {
      token = session?.access_token ?? null;
    });
    made.auth.getSession().then(
      ({ data }) => {
        token ??= data.session?.access_token ?? null;
      },
      () => {},
    );
  }
  return client;
}

/**
 * `next` if it is a path on this site; anything else becomes "/". It is resolved the way the
 * browser would, so tricks like "/\t/evil.example" (browsers drop tabs and newlines, leaving
 * "//evil.example") cannot lead to another site. The resolved path is checked too: dot segments
 * ("/.//evil.example") resolve to a path that itself starts with "//".
 */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith("/")) return "/";
  // Rendered on the server there is no location; any fixed origin gives the same answer.
  const origin = typeof location === "undefined" ? "http://ebb.invalid" : location.origin;
  try {
    const url = new URL(next, origin);
    const path = url.pathname + url.search + url.hash;
    if (url.origin === origin && !path.startsWith("//") && !path.startsWith("/\\")) return path;
  } catch {
    // not a URL at all
  }
  return "/";
}

/** Remember the choice, rebuild the client for the right storage, and go to Google. */
export async function signInWithGoogle(remember: boolean, next: string): Promise<void> {
  localStorage.setItem(REMEMBER_KEY, String(remember));
  // Nothing of an earlier session may stay in the storage this one will not use.
  (remember ? sessionStorage : localStorage).removeItem(STORAGE_KEY);
  client = null;
  const { error } = await supabase().auth.signInWithOAuth({
    provider: "google",
    options: {
      redirectTo: `${location.origin}/auth/callback?next=${encodeURIComponent(safeNext(next))}`,
      // Google asks which account each time, so after Sign out someone else can sign in.
      queryParams: { prompt: "select_account" },
    },
  });
  if (error) throw error;
}

/** The signed-in user's access token (refreshed when due), or null when signed out. */
export async function accessToken(): Promise<string | null> {
  const { data } = await supabase().auth.getSession();
  token = data.session?.access_token ?? null;
  return token;
}

// Set once the page is on its way to sign-in, so nothing else redirects it somewhere else.
let leaving = false;

/** Whether signOut or sessionEnded has started taking the page to sign-in. */
export function isLeaving(): boolean {
  return leaving;
}

export async function signOut(): Promise<void> {
  leaving = true;
  await supabase()
    .auth.signOut({ scope: "local" })
    .catch(() => {
      // offline or already signed out: the stored session is cleared below anyway
    });
  for (const storage of [localStorage, sessionStorage]) storage.removeItem(STORAGE_KEY);
  token = null;
  // A full page load, on purpose: it drops everything the signed-out page held in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  location.assign("/sign-in");
}

/**
 * The session is gone: forget it, then go to sign-in and back here. Does nothing on the
 * sign-in pages themselves, and only once however many requests failed together.
 */
export function sessionEnded(): void {
  if (leaving || location.pathname === "/sign-in" || location.pathname.startsWith("/auth/")) return;
  leaving = true;
  // The backend rejected this session: sign-in must not find it and send the user straight back.
  for (const storage of [localStorage, sessionStorage]) storage.removeItem(STORAGE_KEY);
  token = null;
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- see signOut
  location.assign(`/sign-in?ended=1&next=${encodeURIComponent(location.pathname + location.search)}`);
}
