"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ThemeToggle } from "@/components/Header";
import { safeNext, signInWithGoogle, supabase } from "@/lib/auth";
import styles from "./page.module.css";

function SignIn() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [remember, setRemember] = useState(true);
  const [failed, setFailed] = useState(false);

  // Already signed in (the stored session is read first): nothing to do here.
  useEffect(() => {
    let alive = true;
    supabase()
      .auth.getSession()
      .then(({ data }) => {
        if (alive && data.session) router.replace(next);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [next, router]);

  async function start() {
    setFailed(false);
    try {
      await signInWithGoogle(remember, next);
    } catch {
      setFailed(true);
    }
  }

  const message = params.has("error") || failed
    ? "Google sign-in didn't finish. Try again."
    : params.get("ended") === "1"
      ? "Your session ended. Sign in again."
      : null;

  return (
    <main className={styles.page}>
      <div className={styles.top}>
        <ThemeToggle />
      </div>
      <div className={styles.center}>
        <div className={styles.card}>
          <div className={styles.intro}>
            <h1 className={styles.title}>Welcome back</h1>
            <p className={styles.lede}>Sign in to pick up where your memory left off.</p>
          </div>
          {message && (
            <p role="alert" className={styles.message}>
              {message}
            </p>
          )}
          <button type="button" onClick={start} className={`${styles.google} hov`}>
            <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" className={styles.icon}>
              <circle cx="12" cy="12" r="9" />
              <path d="M12 12h6M16.5 7.5A6 6 0 1 0 18 13" />
            </svg>
            Continue with Google
          </button>
          <label className={styles.remember}>
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            Remember me
          </label>
        </div>
      </div>
    </main>
  );
}

export default function SignInPage() {
  return (
    <Suspense>
      <SignIn />
    </Suspense>
  );
}
