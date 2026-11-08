import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { isLeaving, signInSetupError, supabase } from "@/lib/auth";
import AuthGate from "./AuthGate";

let path = "/study/1";
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  usePathname: () => path,
}));
vi.mock("@/lib/auth", () => ({ supabase: vi.fn(), isLeaving: vi.fn(), signInSetupError: vi.fn() }));

const NOT_SET_UP = "Sign-in isn't set up: SUPABASE_URL is not set.";

let listener: (event: string) => void = () => {};
function session(has: boolean) {
  vi.mocked(supabase).mockReturnValue({
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: has ? { access_token: "t" } : null } }),
      onAuthStateChange: vi.fn((cb) => {
        listener = cb;
        return { data: { subscription: { unsubscribe: vi.fn() } } };
      }),
    },
  } as never);
}

describe("AuthGate", () => {
  beforeEach(() => {
    path = "/study/1";
    vi.clearAllMocks();
    vi.mocked(isLeaving).mockReturnValue(false);
    vi.mocked(signInSetupError).mockReturnValue(null);
    window.history.replaceState(null, "", "/");
  });

  it("says sign-in isn't set up, without making a client, when the build had no Supabase URL", () => {
    vi.mocked(signInSetupError).mockReturnValue(NOT_SET_UP);
    render(<AuthGate>private</AuthGate>);
    expect(screen.getByRole("alert")).toHaveTextContent(NOT_SET_UP);
    expect(screen.queryByText("private")).not.toBeInTheDocument();
    expect(supabase).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("still lets the sign-in page render when sign-in isn't set up", () => {
    path = "/sign-in";
    vi.mocked(signInSetupError).mockReturnValue(NOT_SET_UP);
    render(<AuthGate>public</AuthGate>);
    expect(screen.getByText("public")).toBeInTheDocument();
  });

  it("shows the privacy page to a signed-out visitor, without sending them to sign in", () => {
    path = "/privacy";
    session(false);
    render(<AuthGate>public</AuthGate>);
    expect(screen.getByText("public")).toBeInTheDocument();
    expect(supabase).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("keeps the query string in next", async () => {
    window.history.replaceState(null, "", "/study/1?tab=2");
    session(false);
    render(<AuthGate>private</AuthGate>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in?next=%2Fstudy%2F1%3Ftab%3D2"));
  });

  it("leaves the redirect to sessionEnded or signOut while the page is leaving", async () => {
    session(true);
    render(<AuthGate>private</AuthGate>);
    await screen.findByText("private");
    vi.mocked(isLeaving).mockReturnValue(true);
    listener("SIGNED_OUT");
    await waitFor(() => expect(screen.queryByText("private")).not.toBeInTheDocument());
    expect(replace).not.toHaveBeenCalled();
  });

  it("sends a signed-out visitor to sign-in and shows nothing", async () => {
    session(false);
    render(<AuthGate>private</AuthGate>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in?next=%2Fstudy%2F1"));
    expect(screen.queryByText("private")).not.toBeInTheDocument();
  });

  it("shows nothing until the session is known, then the page", async () => {
    session(true);
    render(<AuthGate>private</AuthGate>);
    expect(screen.queryByText("private")).not.toBeInTheDocument();
    expect(await screen.findByText("private")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it.each(["/sign-in", "/auth/callback"])("lets %s render without a session", (p) => {
    path = p;
    session(false);
    render(<AuthGate>public</AuthGate>);
    expect(screen.getByText("public")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("sends a sign-out event to sign-in", async () => {
    session(true);
    render(<AuthGate>private</AuthGate>);
    await screen.findByText("private");
    listener("SIGNED_OUT");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in?next=%2Fstudy%2F1"));
  });
});
