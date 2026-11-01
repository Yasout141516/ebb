# Milestone 6, part 1 — Sign in with Google

Owner-approved scope, 2026-11-01. Hosting is part 2, decided later.

## Why

Ebb is the owner's portfolio project: one complete AI app built on LangGraph. Recruiters will
sign in and try it themselves; a separate product video presents how it works. A real product
needs real, secure accounts, so sign-in comes first and deployment follows.

Milestone 5 (flashcards, exam, PDF export, resource search) was cut by the owner on 2026-11-01:
it would make the app convoluted, and lessons already search the web.

## What gets built

1. **A sign-in page**, built like the prototype's `01 Sign in` screen ("Welcome back", "Sign in to
   pick up where your memory left off."), with exactly:
   - one **Continue with Google** button;
   - a **Remember me** checkbox.
   No email link, no password, no Terms/Privacy links (the prototype's email form and footer
   are left out: the owner wants a login page "without any complications").
2. **Every page needs a signed-in user.** Signed out, any page sends you to the sign-in page;
   after signing in you come back where you were going (or to the workspace).
3. **Anyone with a Google account can sign in.** No invite list. A first-time user gets the
   existing empty onboarding (type a topic or upload notes); a returning user their workspace.
4. **Each user sees only their own data**, on every page and every API request, even with a
   guessed or copied URL. The backend takes the user from the verified login token on each
   request, never from the browser's word.
5. **Remember me:** ticked, you stay signed in on that browser until you sign out; unticked,
   you are signed out when the browser is closed.
6. **Sign out** in the header.
7. **The Costs page is for admins only.** A setting lists the admin Google emails (the
   owner's). The backend refuses the Costs data to anyone else, and the header shows the Costs
   link only to admins. The Costs page keeps showing every user's calls (its tenant view).

Everything else stays as it is: lessons, quiz, disputes, dashboard, the 300-calls-a-day cap
(per user), the CLI.

## Non-goals

- Hosting (Vercel, Render or Cloud Run, Supabase Postgres): part 2, later.
- Changing models or keys: the owner will swap the Groq key later. All users share the
  configured keys until then.
- A demo or ready-made subject, guest access, email or password sign-in, profile pages,
  account deletion, roles beyond "admin".

## Anti-goals (a failure even if it "works")

- One user able to read or change another user's subjects, notes, sessions, lessons or
  progress through any route.
- Ebb storing passwords or Google tokens.
- A sign-in screen that looks unlike the prototype, or adds steps the owner didn't ask for.

## Decided

- **Supabase Auth with Google** handles sign-in and issues the login tokens (the original
  plan's choice: no password handling of our own). The owner creates a free Supabase project
  and a Google OAuth client; the README walks through both.
- **The app's data stays in the local Postgres for now.** Supabase is used for sign-in only in
  this part; moving the data to Supabase Postgres belongs with hosting.
- **The backend verifies the token on every request** (signature, expiry, issuer/audience
  against the Supabase project) and uses its `sub` as the user id; every store call already
  takes `user_id` first (E1). A user's `profiles` row is created on their first request.
- **Docker stays the one way to run Ebb** (owner, 2026-10-23). Sign-in must work at
  `http://localhost:3000` in that setup.
- **The CLI keeps working locally** as the configured dev user (`EBB_DEV_USER_ID`), with no
  sign-in: it runs on the owner's machine against the local database.
- **Start clean** (owner, 2026-11-01): the owner's Google account starts empty like anyone
  else's. The data studied so far stays in the database under the dev user, reachable from the
  CLI only; nothing is moved or re-keyed, and the web app never shows the dev user's data.
- **Build like the prototype** (owner, 2026-10-23): layout, spacing, colours, fonts, copy, minus
  the parts named above.

- **Every URL with an id is checked against the signed-in user**: subjects, concepts, sources,
  drafts, study sessions (start, resume, reply, discard, release, heartbeat), lessons and learn
  replies. Another user's id answers 404, exactly like an id that doesn't exist; a session or
  thread id is never treated as a secret. Tests sign in as two users and check every route.
- **No new usage limits** (owner: the shared key is fine "up to that"). The per-user
  300-calls-a-day cap stays as it is; models and keys are the owner's later change.

## Claude's calls (check these)

- The user is resolved per request: the shared `Services` keeps the store, graphs and tutor,
  and the request's user id (already passed first to every store call, and already set as the
  request scope the gateway records under) replaces `services.user_id`. Whatever is bound to
  the fixed dev user today becomes per request.
- `profiles` gets no foreign key to Supabase's `auth.users` in this part (the data isn't in
  Supabase yet); a user's row is inserted on their first request.
- Admin matching uses the token's email, compared case-insensitively, and only when the token's
  `app_metadata` (set by Supabase, not the user) shows a Google sign-in: `provider` is `google`
  or `providers` includes it. `user_metadata` never counts, since any signed-in user can change
  it (final review, ruling R11).

## Left to the builder

- The Supabase client libraries and how the frontend keeps the session (Remember me maps to
  persistent vs. per-browser-session storage).
- How the token reaches the API, including Server-Sent Event streams and the request a closing
  tab sends to release its session (it cannot wait for a CORS preflight today).
- The verification library and key handling (Supabase's published signing keys or the project
  secret), and how tests run without real Google sign-in.
- Error copy for a failed or cancelled Google sign-in and an expired session, in the app's
  existing voice.
- The admin setting's name and format.
