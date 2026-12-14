import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { GradeCard as Model } from "@/lib/session";
import type { Citation, Grade } from "@/lib/types";
import GradeCard from "./GradeCard";

const cite = (over: Partial<Citation>): Citation => ({
  kind: "chunk",
  ref: "c1",
  label: "CSE321_Wk1-6.pdf · p. 12",
  page: 12,
  quote: "A recursive resolver caches each answer it receives.",
  name: "CSE321_Wk1-6.pdf",
  heading: null,
  title: null,
  ...over,
});

const grade = (over: Partial<Grade> = {}): Grade => ({
  value: "partial",
  explanation: "You have the purpose right.",
  misconception: null,
  claims: [],
  citations: [],
  general_knowledge: false,
  ...over,
});

const card = (over: Partial<Model> = {}): Model => ({
  kind: "grade",
  id: "g1",
  grade: grade(),
  canDispute: false,
  dispute: null,
  ...over,
});

describe("GradeCard", () => {
  it("labels chips as the prototype does, notes before web, and never shows an empty chip", () => {
    const citations = [
      cite({ kind: "web", ref: "w1", label: "cloudflare.com · What is DNS?", quote: "Resolvers cache.", name: "cloudflare.com" }),
      cite({ ref: "c1" }),
      cite({ ref: "c2", label: "", quote: "No label." }),
      cite({ ref: "c3", label: "networks.md · § TTL", page: null, heading: "TTL", quote: "  " }),
      cite({ ref: "c4", label: "networks.md · § TTL", page: null, heading: "TTL", quote: "Each record carries a TTL." }),
      cite({ ref: "c5", label: "notes.txt", page: null, quote: "Resolvers cache answers." }),
    ];
    render(<GradeCard card={card({ grade: grade({ citations }) })} onDispute={() => {}} />);
    const chips = screen.getAllByRole("button", { name: /^\[.+\]$/ });
    expect(chips.map((c) => c.textContent)).toEqual(["[Notes p.12]", "[Notes § TTL]", "[Notes]", "[cloudflare.com]"]);
    expect(chips[0]).toHaveAccessibleDescription("From your notes · CSE321_Wk1-6.pdf · p. 12");
    expect(chips[3]).toHaveAccessibleDescription("From the web · cloudflare.com · What is DNS?");
  });

  it("opens a popover with the label and the quote, and no link", async () => {
    render(<GradeCard card={card({ grade: grade({ citations: [cite({})] }) })} onDispute={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "[Notes p.12]" }));
    const popover = screen.getByRole("dialog", { name: "Source snippet" });
    expect(within(popover).getByText("CSE321_Wk1-6.pdf · p. 12")).toBeInTheDocument();
    expect(popover).toHaveTextContent("“A recursive resolver caches each answer it receives.”");
    expect(within(popover).queryByRole("link")).not.toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows one chip for two quotes from the same place, and both quotes when it opens", async () => {
    const place = { ref: "c9", label: "net.md · § Subnetting", page: null, heading: "Subnetting" };
    const citations = [
      cite({ ...place, quote: "Apply a bitwise AND." }),
      cite({ ...place, quote: "A /24 has 8 host bits." }),
      cite({ ref: "c1" }),
    ];
    render(<GradeCard card={card({ grade: grade({ citations }) })} onDispute={() => {}} />);
    const chips = screen.getAllByRole("button", { name: /^\[.+\]$/ });
    expect(chips.map((c) => c.textContent)).toEqual(["[Notes § Subnetting]", "[Notes p.12]"]);
    await userEvent.click(chips[0]);
    const popover = screen.getByRole("dialog", { name: "Source snippet" });
    expect(within(popover).getByText("net.md · § Subnetting")).toBeInTheDocument();
    expect(popover).toHaveTextContent("“Apply a bitwise AND.”");
    expect(popover).toHaveTextContent("“A /24 has 8 host bits.”");
  });

  it("labels general knowledge instead of sources", () => {
    render(<GradeCard card={card({ grade: grade({ general_knowledge: true }) })} onDispute={() => {}} />);
    expect(screen.getByText("General knowledge · not from your notes")).toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("shows the verdict and offers Dispute grade only when it can be disputed", async () => {
    const onDispute = vi.fn();
    const { rerender } = render(<GradeCard card={card()} onDispute={onDispute} />);
    expect(screen.getByRole("article", { name: "Grade: Partial" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dispute grade" })).not.toBeInTheDocument();
    rerender(<GradeCard card={card({ canDispute: true })} onDispute={onDispute} />);
    await userEvent.click(screen.getByRole("button", { name: "Dispute grade" }));
    expect(onDispute).toHaveBeenCalledWith("g1");
  });

  it("shows the re-check while it runs and its result after", () => {
    const { rerender } = render(<GradeCard card={card({ dispute: "checking" })} onDispute={() => {}} />);
    expect(screen.getByText("Dispute sent. A second grader is re-checking your answer…")).toBeInTheDocument();
    rerender(
      <GradeCard
        card={card({
          dispute: {
            outcome: "changed",
            original_grade: "partial",
            new_grade: "correct",
            explanation: "",
            citations: [cite({})],
            concept: "Subnetting",
            stage: 3,
          },
        })}
        onDispute={() => {}}
      />,
    );
    const status = screen.getByText(/Raised to Correct/).closest("p")!;
    // Said once: "Re-check complete." heads the line, which does not repeat "Re-check:".
    expect(status).toHaveTextContent(
      /^Re-check complete\. Raised to Correct — Subnetting back to ●●●○○ level 3\.$/,
    );
    expect(screen.getByRole("article", { name: "Grade: Correct" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "[Notes p.12]" })).toHaveLength(1);
  });

  it("words every re-check outcome as the CLI does", () => {
    const { rerender } = render(<GradeCard card={card({ dispute: { outcome: "refused" } })} onDispute={() => {}} />);
    expect(screen.getByText("Only short-answer grades from this session can be disputed.")).toBeInTheDocument();
    expect(screen.queryByText("Re-check complete.")).not.toBeInTheDocument();
    rerender(<GradeCard card={card({ dispute: { outcome: "failed" } })} onDispute={() => {}} />);
    expect(screen.getByText("Couldn't re-check right now — the grade stands.")).toBeInTheDocument();
    const base = { original_grade: "correct" as const, citations: [], concept: "DNS", stage: 1 };
    rerender(
      <GradeCard
        card={card({ dispute: { ...base, outcome: "voided", new_grade: null, explanation: "" } })}
        onDispute={() => {}}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/^Re-check complete\. The question was ambiguous — that answer no longer counts\.$/);
    rerender(
      <GradeCard
        card={card({ dispute: { ...base, outcome: "upheld", new_grade: null, explanation: "TTL is set by the zone." } })}
        onDispute={() => {}}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/^Re-check complete\. The grade stands — TTL is set by the zone\.$/);
    rerender(
      <GradeCard
        card={card({ dispute: { ...base, outcome: "changed", new_grade: "partial", explanation: "" } })}
        onDispute={() => {}}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/^Re-check complete\. Lowered to Partial — DNS now ●○○○○ level 1\.$/);
  });
});
