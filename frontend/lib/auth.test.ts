import { afterEach, describe, expect, it } from "vitest";
import { REMEMBER_KEY, remembered, safeNext } from "./auth";

describe("safeNext", () => {
  it("keeps a path on this site", () => {
    expect(safeNext("/study/1?x=2")).toBe("/study/1?x=2");
  });

  it.each(["//evil.example", "/\\evil.example", "https://evil.example", "", null, undefined])(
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
