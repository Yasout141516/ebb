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

let client: SupabaseClient | null = null;

/**
 * The page's one Supabase client, made on first use (the build inlines the two NEXT_PUBLIC_
 * values; nothing needs them until a page asks). Unticked "Remember me" keeps the session in
 * sessionStorage, so it ends with the tab or browser.
 */
export function supabase(): SupabaseClient {
  client ??= createClient(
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
  return client;
}

/** `next` if it is a path on this site; anything else (another site, a bare "//") becomes "/". */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  return next;
}

/** Remember the choice, rebuild the client for the right storage, and go to Google. */
export async function signInWithGoogle(remember: boolean, next: string): Promise<void> {
  localStorage.setItem(REMEMBER_KEY, String(remember));
  client = null;
  const { error } = await supabase().auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: `${location.origin}/auth/callback?next=${encodeURIComponent(safeNext(next))}` },
  });
  if (error) throw error;
}

/** The signed-in user's access token (refreshed when due), or null when signed out. */
export async function accessToken(): Promise<string | null> {
  const { data } = await supabase().auth.getSession();
  return data.session?.access_token ?? null;
}

export async function signOut(): Promise<void> {
  await supabase()
    .auth.signOut({ scope: "local" })
    .catch(() => {
      // offline or already signed out: the stored session is cleared below anyway
    });
  for (const storage of [localStorage, sessionStorage]) storage.removeItem(STORAGE_KEY);
  // A full page load, on purpose: it drops everything the signed-out page held in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  location.assign("/sign-in");
}

/** The session is gone: back to sign-in, then back here. */
export function sessionEnded(): void {
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- see signOut
  location.assign(`/sign-in?ended=1&next=${encodeURIComponent(location.pathname + location.search)}`);
}
