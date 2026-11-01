"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { isLeaving, supabase } from "@/lib/auth";

/** The pages that must render without a session: the sign-in screen and the OAuth return. */
const isPublic = (path: string) => path === "/sign-in" || path.startsWith("/auth/");

/**
 * Every other page needs a session. Until the stored session has been read it renders
 * nothing, so a signed-out visitor never sees (or fetches) anything private before being
 * sent to sign-in.
 */
export default function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [signedIn, setSignedIn] = useState(false);
  const open = isPublic(pathname);

  useEffect(() => {
    if (open) return;
    let alive = true;
    const toSignIn = () => {
      // signOut and sessionEnded are already taking the page to sign-in, with their own address.
      if (isLeaving()) return;
      router.replace(`/sign-in?next=${encodeURIComponent(pathname + window.location.search)}`);
    };
    const auth = supabase().auth;
    auth.getSession().then(
      ({ data }) => {
        if (!alive) return;
        if (data.session) setSignedIn(true);
        else toSignIn();
      },
      () => alive && toSignIn(),
    );
    const { data } = auth.onAuthStateChange((event) => {
      if (event === "SIGNED_OUT" && alive) {
        setSignedIn(false);
        toSignIn();
      }
    });
    return () => {
      alive = false;
      data.subscription.unsubscribe();
    };
  }, [open, pathname, router]);

  return open || signedIn ? children : null;
}
