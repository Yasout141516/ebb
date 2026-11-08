import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { signInSetupError, signInWithGoogle, supabase } from "@/lib/auth";
import SignIn from "./page";

let query = "";
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(query),
}));
vi.mock("@/lib/auth", async () => ({
  ...(await vi.importActual<typeof import("@/lib/auth")>("@/lib/auth")),
  signInWithGoogle: vi.fn().mockResolvedValue(undefined),
  signInSetupError: vi.fn(),
  supabase: vi.fn(),
}));

function session(has: boolean) {
  vi.mocked(supabase).mockReturnValue({
    auth: { getSession: vi.fn().mockResolvedValue({ data: { session: has ? { access_token: "t" } : null } }) },
  } as never);
}

describe("sign-in page", () => {
  beforeEach(() => {
    query = "";
    vi.clearAllMocks();
    vi.mocked(signInSetupError).mockReturnValue(null);
    session(false);
  });

  it("says sign-in isn't set up, without making a client, when the build had no Supabase URL", async () => {
    vi.mocked(signInSetupError).mockReturnValue("Sign-in isn't set up: SUPABASE_URL is not set.");
    query = "ended=1";
    render(<SignIn />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in isn't set up: SUPABASE_URL is not set.");
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
    expect(supabase).not.toHaveBeenCalled();
  });

  it("has one top-level heading, the card's", async () => {
    render(<SignIn />);
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Welcome back");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("offers Google and Remember me, and no email field", async () => {
    render(<SignIn />);
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(screen.getByText("Sign in to pick up where your memory left off.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Remember me" })).toBeChecked();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("shows the pitch panel with the forgetting-curve figure", async () => {
    render(<SignIn />);
    expect(await screen.findByText("Learn against the forgetting curve.")).toBeInTheDocument();
    expect(screen.getByText(/grades your answers against your own notes/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Memory strength over two weeks/ })).toBeInTheDocument();
    expect(screen.getByText("Day 7")).toBeInTheDocument();
    expect(screen.getByText(/remember it in May than cram it in April/)).toBeInTheDocument();
  });

  it("signs in remembering, with next from the address", async () => {
    query = "next=%2Fstudy%2F1";
    render(<SignIn />);
    await userEvent.click(await screen.findByRole("button", { name: "Continue with Google" }));
    expect(signInWithGoogle).toHaveBeenCalledWith(true, "/study/1");
  });

  it("passes false when Remember me is unticked", async () => {
    render(<SignIn />);
    await userEvent.click(await screen.findByRole("checkbox", { name: "Remember me" }));
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect(signInWithGoogle).toHaveBeenCalledWith(false, "/");
  });

  it("says the session ended", async () => {
    query = "ended=1";
    render(<SignIn />);
    expect(await screen.findByText("Your session ended. Sign in again.")).toBeInTheDocument();
  });

  it("says Google sign-in didn't finish", async () => {
    query = "error=1";
    render(<SignIn />);
    expect(await screen.findByText("Google sign-in didn't finish. Try again.")).toBeInTheDocument();
  });

  it("sends a signed-in visitor on to next", async () => {
    session(true);
    query = "next=%2Fprogress%2F2";
    render(<SignIn />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/progress/2"));
  });

  it("does not follow an off-site next", async () => {
    session(true);
    query = "next=%2F%2Fevil.example";
    render(<SignIn />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
  });

  it("links to the privacy page", () => {
    render(<SignIn />);
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
  });
});
