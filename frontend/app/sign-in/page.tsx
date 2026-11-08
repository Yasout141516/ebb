"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ThemeToggle } from "@/components/Header";
import { safeNext, signInSetupError, signInWithGoogle, supabase } from "@/lib/auth";
import styles from "./page.module.css";

function SignIn() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [remember, setRemember] = useState(true);
  const [failed, setFailed] = useState(false);
  const setupError = signInSetupError();

  // Already signed in (the stored session is read first): nothing to do here.
  useEffect(() => {
    if (setupError) return;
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
  }, [setupError, next, router]);

  async function start() {
    setFailed(false);
    try {
      await signInWithGoogle(remember, next);
    } catch {
      setFailed(true);
    }
  }

  const message = setupError
    ? setupError
    : params.has("error") || failed
      ? "Google sign-in didn't finish. Try again."
      : params.get("ended") === "1"
        ? "Your session ended. Sign in again."
        : null;

  return (
    <div className={styles.root}>
      <section className={styles.panel}>
        <div className={styles.brand}>
          <svg width="18" height="26" viewBox="0 0 18 26" aria-hidden="true">
            <rect x="1" y="1" width="16" height="24" rx="5" className={styles.markOutline} />
            <rect x="3.5" y="11" width="11" height="11.5" rx="2.5" className={styles.markFill} />
          </svg>
          <span className={styles.name}>Ebb</span>
        </div>
        <div className={styles.pitch}>
          {/* Looks like a heading; the page's one h1 is the card's "Welcome back". */}
          <p className={styles.headline}>Learn against the forgetting curve.</p>
          <p className={styles.pitchLine}>
            Ebb quizzes you, grades your answers against your own notes, and brings each idea back just before it
            slips away.
          </p>
          <figure className={styles.figure}>
            <svg
              viewBox="0 0 480 200"
              width="100%"
              role="img"
              aria-label="Memory strength over two weeks: without review it decays steadily; with reviews on days 1, 3 and 7 it climbs back each time and decays more slowly."
              className={styles.chart}
            >
              <line x1="20" y1="180" x2="470" y2="180" className={styles.axis} />
              <path d="M20 26 C 70 110, 150 160, 470 172" className={styles.decay} />
              <path
                d="M20 26 C 40 66, 60 80, 82 88 L82 30 C 112 66, 142 78, 172 82 L172 28 C 220 54, 262 66, 302 70 L302 26 C 362 44, 412 52, 470 56"
                className={styles.review}
              />
              <circle cx="82" cy="30" r="4" className={styles.dot} />
              <circle cx="172" cy="28" r="4" className={styles.dot} />
              <circle cx="302" cy="26" r="4" className={styles.dot} />
              <text x="82" y="196" textAnchor="middle" className={styles.tick}>Day 1</text>
              <text x="172" y="196" textAnchor="middle" className={styles.tick}>Day 3</text>
              <text x="302" y="196" textAnchor="middle" className={styles.tick}>Day 7</text>
              <text x="470" y="164" textAnchor="end" className={styles.tickNote}>without review</text>
              <text x="470" y="46" textAnchor="end" className={styles.tickAccent}>with Ebb</text>
            </svg>
          </figure>
        </div>
        <p className={styles.foot}>
          Built for students who would rather remember it in May than cram it in April.
        </p>
      </section>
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
          <button type="button" onClick={start} disabled={setupError !== null} className={`${styles.google} hov`}>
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
          <p className={styles.legal}>
            <Link href="/privacy">Privacy</Link>
          </p>
        </div>
      </div>
      </main>
    </div>
  );
}

export default function SignInPage() {
  return (
    <Suspense>
      <SignIn />
    </Suspense>
  );
}
