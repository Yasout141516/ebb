import { render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { signInSetupError, supabase } from "@/lib/auth";
import Callback from "./page";

let query = "";
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(query),
}));
vi.mock("@/lib/auth", async () => ({
  ...(await vi.importActual<typeof import("@/lib/auth")>("@/lib/auth")),
  signInSetupError: vi.fn(),
  supabase: vi.fn(),
}));

function session(has: boolean) {
  vi.mocked(supabase).mockReturnValue({
    auth: { getSession: vi.fn().mockResolvedValue({ data: { session: has ? { access_token: "t" } : null } }) },
  } as never);
}

describe("auth callback", () => {
  beforeEach(() => {
    query = "";
    vi.clearAllMocks();
    vi.mocked(signInSetupError).mockReturnValue(null);
  });

  it("goes back to sign-in, without making a client, when sign-in isn't set up", async () => {
    vi.mocked(signInSetupError).mockReturnValue("Sign-in isn't set up: SUPABASE_URL is not set.");
    query = "next=%2Fstudy%2F1&code=abc";
    render(<Callback />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in"));
    expect(supabase).not.toHaveBeenCalled();
  });

  it("goes to next once there is a session", async () => {
    session(true);
    query = "next=%2Fstudy%2F1&code=abc";
    render(<Callback />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/study/1"));
  });

  it("goes back to sign-in with an error when Google reports one", async () => {
    session(true);
    query = "error=access_denied";
    render(<Callback />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in?error=1"));
  });

  it("goes back to sign-in with an error when no session results", async () => {
    session(false);
    query = "code=abc";
    render(<Callback />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in?error=1"));
  });
});
