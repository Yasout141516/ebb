import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The Supabase client is replaced; each test gets a fresh auth module (and so a fresh client).
const auth = {
  signInWithOAuth: vi.fn(),
  signOut: vi.fn(),
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
};
const createClient = vi.fn(() => ({ auth }));
vi.mock("@supabase/supabase-js", () => ({ createClient }));

const assign = vi.fn();

beforeEach(() => {
  vi.resetModules();
  auth.signInWithOAuth.mockResolvedValue({ error: null });
  auth.signOut.mockResolvedValue({ error: null });
  auth.getSession.mockResolvedValue({ data: { session: { access_token: "seed" } } });
  vi.stubGlobal("location", { origin: "http://localhost:3000", assign, pathname: "/", search: "" });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("signInWithGoogle", () => {
  // select_account: after Sign out, the next sign-in may choose another Google account.
  it("stores the choice and asks Google to come back to the callback with a safe next", async () => {
    const { signInWithGoogle, REMEMBER_KEY } = await import("./auth");
    await signInWithGoogle(false, "/study/1?x=2");
    expect(localStorage.getItem(REMEMBER_KEY)).toBe("false");
    expect(auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: "google",
      options: {
        redirectTo: "http://localhost:3000/auth/callback?next=%2Fstudy%2F1%3Fx%3D2",
        queryParams: { prompt: "select_account" },
      },
    });
  });

  it("sends an unsafe next to the home page", async () => {
    const { signInWithGoogle } = await import("./auth");
    await signInWithGoogle(true, "//evil.example");
    expect(auth.signInWithOAuth.mock.calls[0][0].options.redirectTo).toBe(
      "http://localhost:3000/auth/callback?next=%2F",
    );
  });

  it("keeps an unticked session in sessionStorage", async () => {
    const { signInWithGoogle } = await import("./auth");
    await signInWithGoogle(false, "/");
    const options = (createClient.mock.calls[0] as unknown[])[2] as { auth: { storage: Storage } };
    expect(options.auth.storage).toBe(sessionStorage);
  });
});

describe("signInWithGoogle storage", () => {
  it("drops an old session from the storage it will not use", async () => {
    const { signInWithGoogle, STORAGE_KEY } = await import("./auth");
    localStorage.setItem(STORAGE_KEY, "old");
    await signInWithGoogle(false, "/");
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    sessionStorage.setItem(STORAGE_KEY, "old");
    await signInWithGoogle(true, "/");
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
  });
});

describe("sessionEnded", () => {
  const at = (pathname: string, search = "") =>
    vi.stubGlobal("location", { origin: "http://localhost:3000", assign, pathname, search });

  it("forgets the session, then goes to sign-in with the page to come back to", async () => {
    const { sessionEnded, currentToken, supabase, STORAGE_KEY } = await import("./auth");
    supabase();
    await vi.waitFor(() => expect(currentToken()).toBe("seed"));
    localStorage.setItem(STORAGE_KEY, "x");
    sessionStorage.setItem(STORAGE_KEY, "y");
    at("/study/1", "?a=b");
    assign.mockImplementation(() => {
      // already forgotten by the time the browser leaves
      expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
      expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
      expect(currentToken()).toBeNull();
    });
    sessionEnded();
    expect(assign).toHaveBeenCalledWith("/sign-in?ended=1&next=%2Fstudy%2F1%3Fa%3Db");
  });

  it("redirects once however many requests fail together", async () => {
    const { sessionEnded } = await import("./auth");
    at("/study/1");
    sessionEnded();
    sessionEnded();
    expect(assign).toHaveBeenCalledOnce();
  });

  it.each(["/sign-in", "/auth/callback"])("does nothing on %s", async (path) => {
    const { sessionEnded } = await import("./auth");
    at(path);
    sessionEnded();
    expect(assign).not.toHaveBeenCalled();
  });
});

describe("isLeaving", () => {
  it("is false until sessionEnded or signOut starts, and not set on the sign-in pages", async () => {
    const { isLeaving, sessionEnded, signOut } = await import("./auth");
    expect(isLeaving()).toBe(false);
    vi.stubGlobal("location", { origin: "http://localhost:3000", assign, pathname: "/sign-in", search: "" });
    sessionEnded();
    expect(isLeaving()).toBe(false);
    const signing = signOut();
    expect(isLeaving()).toBe(true); // already set while signOut's request is in flight
    await signing;
  });

  it("is true once sessionEnded redirects", async () => {
    const { isLeaving, sessionEnded } = await import("./auth");
    vi.stubGlobal("location", { origin: "http://localhost:3000", assign, pathname: "/study/1", search: "" });
    sessionEnded();
    expect(isLeaving()).toBe(true);
  });
});

describe("signOut", () => {
  it("clears both storages and goes to sign-in", async () => {
    const { signOut, currentToken, supabase, STORAGE_KEY } = await import("./auth");
    supabase();
    await vi.waitFor(() => expect(currentToken()).toBe("seed"));
    localStorage.setItem(STORAGE_KEY, "x");
    sessionStorage.setItem(STORAGE_KEY, "y");
    await signOut();
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(currentToken()).toBeNull();
    expect(assign).toHaveBeenCalledWith("/sign-in");
  });
});

describe("currentToken", () => {
  it("follows the session as it changes", async () => {
    const { currentToken, supabase } = await import("./auth");
    expect(currentToken()).toBeNull();
    supabase();
    const listener = auth.onAuthStateChange.mock.calls[0][0];
    listener("TOKEN_REFRESHED", { access_token: "fresh" });
    expect(currentToken()).toBe("fresh");
    listener("SIGNED_OUT", null);
    expect(currentToken()).toBeNull();
  });
});
