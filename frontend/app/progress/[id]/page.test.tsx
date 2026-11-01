import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { signOut } from "@/lib/auth";
import ProgressSubject from "./page";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "s1" }),
  usePathname: () => "/progress/s1",
}));
// Nothing loads: only the page's frame is under test.
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getJson: vi.fn(() => new Promise(() => {})),
}));
vi.mock("@/lib/auth", () => ({ signOut: vi.fn() }));

describe("the progress page's 375 px bar", () => {
  it("has Sign out, since the header is hidden at 375 px", async () => {
    render(<ProgressSubject />);
    const inBar = screen
      .getAllByRole("button", { name: "Sign out" })
      .filter((button) => !button.closest("header"));
    expect(inBar).toHaveLength(1);
    await userEvent.click(inBar[0]);
    expect(signOut).toHaveBeenCalled();
  });
});
