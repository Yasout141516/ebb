import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import PrivacyPage from "./page";

describe("privacy page", () => {
  it("says what Ebb keeps, who handles it and how to have it deleted", () => {
    render(<PrivacyPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Privacy" })).toBeInTheDocument();
    for (const name of ["What Ebb keeps", "Who else handles it", "Keeping and deleting"]) {
      expect(screen.getByRole("heading", { level: 2, name })).toBeInTheDocument();
    }
  });

  it("falls back to the GitHub page when no contact email was set at build time", () => {
    render(<PrivacyPage />);
    expect(screen.getByRole("link", { name: "Ebb's GitHub page" })).toHaveAttribute(
      "href",
      "https://github.com/Yasout141516/ebb",
    );
  });
});
