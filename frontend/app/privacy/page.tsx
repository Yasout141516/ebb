import type { Metadata } from "next";
import Link from "next/link";
import styles from "./page.module.css";

export const metadata: Metadata = { title: "Privacy · Ebb" };

// Set on the host (Vercel) when the site is built; the GitHub page is the fallback contact.
const CONTACT = process.env.NEXT_PUBLIC_CONTACT_EMAIL;
const REPO = "https://github.com/Yasout141516/ebb";
const UPDATED = "8 November 2026";

/** Public (AuthGate lets it through): Google's consent screen links here. */
export default function PrivacyPage() {
  return (
    <main className={styles.page}>
      <article className={styles.body}>
        <p className={styles.back}>
          <Link href="/sign-in">← Ebb</Link>
        </p>
        <h1 className={styles.title}>Privacy</h1>
        <p className={styles.meta}>Last updated {UPDATED}</p>

        <p>
          Ebb is a study tutor built as a portfolio project by one developer. This page says what it keeps about you,
          who else sees it, and how to have it deleted.
        </p>

        <h2>What Ebb keeps</h2>
        <ul>
          <li>
            <strong>Your Google account&apos;s email, name and picture</strong>, from signing in with Google. Ebb uses
            them only to know it&apos;s you. It never asks Google for anything else, such as your contacts or files.
          </li>
          <li>
            <strong>What you study:</strong> your subjects, the notes you upload (their text, split into passages), the
            concepts Ebb finds in them, its lessons and questions, your answers, grades, disputes and review dates.
          </li>
          <li>
            <strong>A record of each AI call</strong> made for you: when, which model, how many tokens and what it
            cost. Not the text itself. Only the developer sees these, to keep the costs in check.
          </li>
        </ul>
        <p>
          Ebb doesn&apos;t use advertising or tracking cookies, and doesn&apos;t sell or share your data with anyone
          beyond the services below.
        </p>

        <h2>Who else handles it</h2>
        <ul>
          <li>
            <strong>Supabase</strong> runs sign-in and stores Ebb&apos;s database (in Singapore).
          </li>
          <li>
            <strong>Render</strong> runs Ebb&apos;s server, and <strong>Vercel</strong> serves this website.
          </li>
          <li>
            <strong>AI model providers</strong> (Groq; Mistral or OpenRouter as backups) receive the parts of your
            notes and answers needed to write a lesson, a question or a grade.
          </li>
          <li>
            <strong>Tavily</strong> receives short web-search queries about the topic you&apos;re studying, never your
            notes or your identity.
          </li>
        </ul>

        <h2>Keeping and deleting</h2>
        <p>
          Your data stays until you ask for it to be deleted. To delete your account and everything Ebb keeps about
          you, or to ask any question about this page,{" "}
          {CONTACT ? (
            <>
              email <a href={`mailto:${CONTACT}`}>{CONTACT}</a>
            </>
          ) : (
            <>
              contact the developer through <a href={REPO}>Ebb&apos;s GitHub page</a>
            </>
          )}
          .
        </p>
      </article>
    </main>
  );
}
