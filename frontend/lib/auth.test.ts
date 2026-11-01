import { afterEach, describe, expect, it, vi } from "vitest";
import { REMEMBER_KEY, remembered, safeNext, signInSetupError } from "./auth";

describe("signInSetupError", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("says so when the website was built without the Supabase URL", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "");
    expect(signInSetupError()).toBe("Sign-in isn't set up: SUPABASE_URL is not set.");
  });

  it("says so when the key is missing", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "https://proj.supabase.co");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "");
    expect(signInSetupError()).toBe("Sign-in isn't set up: SUPABASE_ANON_KEY is not set.");
  });

  it("is null when both are there", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "https://proj.supabase.co");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "anon");
    expect(signInSetupError()).toBeNull();
  });
});

describe("safeNext", () => {
  it("keeps a path on this site", () => {
    expect(safeNext("/study/1?x=2")).toBe("/study/1?x=2");
  });

  it("keeps the hash and drops nothing else", () => {
    expect(safeNext("/progress/1?tab=a#top")).toBe("/progress/1?tab=a#top");
  });

  it.each([
    "//evil.example",
    "/\\evil.example",
    "https://evil.example",
    // Browsers drop tabs and newlines from a URL, so these become //evil.example.
    "/\t/evil.example",
    "/\n/evil.example",
    "/\r\n/evil.example",
    // Dot segments resolve away, leaving //evil.example.
    "/.//evil.example",
    "/..//evil.example",
    "/a/..//evil.example",
    "/%2e//evil.example",
    "/%2e%2e//evil.example",
    "/./\\evil.example",
    "/.\t//evil.example",
    "evil",
    "",
    null,
    undefined,
  ])(
    "sends %j to the home page",
    (next) => {
      expect(safeNext(next)).toBe("/");
    },
  );
});

describe("remembered", () => {
  afterEach(() => localStorage.clear());

  it("defaults to true", () => {
    expect(remembered()).toBe(true);
  });

  it("is false only when the box was unticked", () => {
    localStorage.setItem(REMEMBER_KEY, "false");
    expect(remembered()).toBe(false);
    localStorage.setItem(REMEMBER_KEY, "true");
    expect(remembered()).toBe(true);
  });
});
