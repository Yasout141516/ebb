"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";
import { safeNext, supabase } from "@/lib/auth";

function Finish() {
  const router = useRouter();
  const params = useSearchParams();
  const failed = params.has("error");
  const next = params.get("next");

  useEffect(() => {
    if (failed) {
      router.replace("/sign-in?error=1");
      return;
    }
    let alive = true;
    // The client exchanges the ?code= for a session as it starts; getSession waits for that.
    supabase()
      .auth.getSession()
      .then(
        ({ data }) => alive && router.replace(data.session ? safeNext(next) : "/sign-in?error=1"),
        () => alive && router.replace("/sign-in?error=1"),
      );
    return () => {
      alive = false;
    };
  }, [failed, next, router]);

  return <p style={{ padding: 32, color: "var(--ink-2)" }}>Signing you in…</p>;
}

/** Where Google sends the visitor back to. */
export default function AuthCallback() {
  return (
    <Suspense>
      <Finish />
    </Suspense>
  );
}
