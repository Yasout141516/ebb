import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { summaryPage } from "./fixtures";
import SummaryCards from "./SummaryCards";

describe("SummaryCards", () => {
  it("keeps each time with its unit, so a narrow card breaks only at the slash", () => {
    const summary = { ...summaryPage.summary, ttft_p50_ms: 990, ttft_p95_ms: 37_400 };
    render(<SummaryCards summary={summary} daily={{ used: 1, limit: 300 }} />);
    // Each side is its own unbreakable piece: "37.4" is never left on one line and "s" on the next.
    expect(screen.getByText("990 ms")).toBeInTheDocument();
    expect(screen.getByText("37.4 s")).toBeInTheDocument();
    expect(screen.getByText("990 ms").closest("p")).toHaveTextContent("990 ms / 37.4 s");
  });
});
