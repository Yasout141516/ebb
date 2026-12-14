# Ebb

An adaptive AI study tutor that quizzes you, grades your answers against your own
notes, teaches what you got wrong, and brings each concept back just before you
forget it.

Ebb is built around the Ebbinghaus forgetting curve: knowledge ebbs over time, and
well-timed review raises the tide again. It is a portfolio project in agent
engineering with LangGraph, where code makes every decision (scheduling, mastery,
routing) and the LLM only generates questions, grades and teaches.

## Watch the tutorial

A 4-minute narrated tour of every feature, shot on the real app with the real tutor
([download the video](https://github.com/Yasout141516/ebb/releases/download/tutorial-video/ebb-tutorial.mp4),
[subtitles](https://github.com/Yasout141516/ebb/releases/download/tutorial-video/ebb-tutorial.srt)).

[![Ebb tutorial video](docs/tutorial-video.jpg)](https://github.com/Yasout141516/ebb/releases/tag/tutorial-video)

## Status

Sign in with Google (Supabase, milestone 6 part 1) is built, so each person sees only their own
subjects. Hosting is part 2: Ebb is ready to deploy (see "Deploy" below). Milestone 5 (flashcards, exam mode) was cut. Before that,
milestone 4 of 6 was built: Ebb now has a website (onboarding, the study workspace and a
progress dashboard) on top of a FastAPI backend, next to the terminal app. Milestone 3 added
notes uploads with cited answers, web questions when Ebb repeats itself, grade disputes and a
grading eval (first baseline: 70%). Since then, a pre-milestone-5 round is done: shuffled
multiple-choice options, a role-based LLM gateway (with OpenRouter) that records tokens, time and
estimated cost for every call, a dev-only Costs page, and a learn phase before the quiz.
Next: hosting.

## Run it

You need Docker, a free Groq API key from https://console.groq.com, and a free Supabase
project with Google sign-in turned on (next section).

### Set up sign-in (Supabase and Google)

Ebb has no passwords of its own: Supabase handles "Continue with Google" and gives the website a
login token, which the API checks on every request. You do this once.

1. At https://supabase.com make a free project. Under Project Settings, then API, copy the
   **Project URL** and the **anon / publishable** key (the label depends on the dashboard version).
2. In the Google Cloud console (https://console.cloud.google.com), make or pick a project. Under
   Google Auth Platform (older consoles: APIs & Services, then OAuth consent screen), set up the
   **consent screen**: user type **External**, an app name, your support email, and the scopes
   `email`, `profile` and `openid`. Then **publish** it (Publish app, so its status becomes "In
   production"): in "Testing" status only the test users you list can sign in, and Ebb is meant
   for any Google account. (The default scopes need no Google review.) Then, under Clients (older:
   Credentials), create an **OAuth client ID** of type "Web application". Under "Authorized
   redirect URIs" add your Supabase callback, which Supabase shows you on its Google provider
   page (it looks like `https://<project>.supabase.co/auth/v1/callback`). Copy the client ID and
   secret.
3. In Supabase, under Authentication, then Sign In / Providers, turn on **Google** and paste the
   client ID and secret.
4. In Supabase, under Authentication, then URL Configuration, set the Site URL to
   `http://localhost:3000` and add `http://localhost:3000/auth/callback` to the Redirect URLs.
   Leave email confirmation and secure email change on (Authentication, then Sign In /
   Providers, then Email): they are on by default, and they stop anyone from claiming an
   address that isn't theirs.
5. Put the URL and key in `.env` as `SUPABASE_URL` and `SUPABASE_ANON_KEY`, and your own Google
   address in `EBB_ADMIN_EMAILS` (see the settings below) if you want the Costs page.

The website reads these two values when its image is built, so after changing them run
`docker compose up --build` again; a plain `up` keeps the old values.

**If you already have an Ebb database, back it up first.** The API upgrades the `ebb` database
to the newest migration the first time it connects, so before the first `docker compose up` run
this, with nothing else connected to `ebb` (`up -d db` starts only the database):

```bash
docker compose up -d db
docker exec ebb-db-1 psql -U ebb -d postgres -c "create database ebb_pre005 template ebb"
```

(Older copies, such as `ebb_pre003`, are not touched. This round's migrations are `005` and
`006`, so the copy must be taken before the first start of this version.)

To go back to that copy later, stop the app first (`docker compose stop api web`, and close any
`ebb` terminal), then:

```bash
docker exec ebb-db-1 psql -U ebb -d postgres -c "drop database ebb" -c "create database ebb template ebb_pre005"
```

Then:

```bash
cp .env.example .env              # then put your key in GROQ_API_KEY
docker compose up --build         # starts Postgres, the API (port 8000) and the website
```

Open http://localhost:3000 (not http://127.0.0.1:3000: Supabase sends you back to the Site URL,
`localhost`, and the browser keeps each address's sign-in apart, so starting at 127.0.0.1 makes
the sign-in fail). The first start builds the images, which takes a few minutes.
After pulling a new version (this one adds Python and npm packages), use `--build` again:
plain `docker compose up` reuses the images it already has. The
website, the API and the database are reachable from this computer only. Every page needs you to
sign in: anyone with a Google account can, and each person starts empty and sees only their own
subjects and progress. "Remember me" ticked keeps you signed in on that browser until you sign
out; unticked, the session is kept per tab, so a new tab (or a closed browser) asks you to sign
in again. There is a Sign out button in the header.

**Start clean.** The data you studied before sign-in belongs to the old dev user. It stays in the
database and stays reachable from the terminal app only; the website never shows it, and
nothing was moved. Your Google account starts empty, like anyone else's.

The terminal app still works with no sign-in, as the dev user (`EBB_DEV_USER_ID`), so it sees the
old data, not what a signed-in person made on the website:

```bash
docker compose run --rm ebb new "Computer Networks"
docker compose run --rm ebb study
docker compose run --rm ebb status
```

Settings in `.env`:

- `EBB_TIMEZONE`: your IANA time zone, for example `Asia/Dhaka`. Docker defaults to UTC, which
  can name the wrong day near midnight. The website shows dates in the browser's time zone, so
  set this to match it: lines the server writes ("Next review: Thursday") and "due today" use it.
  Outside Docker, Ebb uses the computer's time zone, or UTC if it can't tell. A name Ebb doesn't
  know stops the terminal app; the website says so in place of its pages (the API uses UTC).
- `EBB_DAILY_AI_CALLS`: the most AI calls (questions, grades, lessons) one user may make per day,
  counted in that time zone. Default 300; the website and the terminal show a clear message when
  it is reached.
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`: your Supabase project's URL and public key (see "Set up
  sign-in"). The API uses the URL to check login tokens against the project's published keys;
  the website gets both when it is built. Without them, sign-in does not work.
- `SUPABASE_JWT_SECRET` (optional): only for an older Supabase project that still signs tokens
  with a shared secret.
- `EBB_ADMIN_EMAILS` (optional): Google addresses, separated by commas, that may open the Costs
  page. An address counts only when that person signed in with Google (Supabase records how,
  and a user cannot change it), and case does not matter. Everyone else is refused by the API
  and sees no Costs link.
- `EBB_WEB_ORIGIN`: the website's address, which the API allows; several separated by commas
  (default `http://localhost:3000,http://127.0.0.1:3000`).

Ebb grades and writes with Groq (`openai/gpt-oss-120b`) unless you choose other models below.
Optional keys in `.env`:
`MISTRAL_API_KEY` (free plan at https://console.mistral.ai) adds Mistral as a fallback when
Groq fails, and is needed for `ebb eval build`. `TAVILY_API_KEY` (free at
https://app.tavily.com) lets Ebb replace a question it is about to repeat with one written
from a web search, and feeds the learn phase's lessons; without it, repeated questions are just
dropped and lessons use your notes only.

### Models, OpenRouter and what calls cost

Every model call goes through one gateway that streams the reply and records the provider,
model, tokens, time to the first token, total time and an estimated cost for each attempt.
Models are chosen per kind of work (a role) as `provider:model`, where the provider is `groq`,
`openrouter` or `mistral`:

- `EBB_TEACH_MODEL`: lessons and the learn phase's answers. Default `groq:openai/gpt-oss-120b`.
- `EBB_QUIZ_MODEL`: writing questions, grading and re-grading. Same default.
- `EBB_EVAL_WRITER_MODEL`: the model `ebb eval build` writes cases with. Default
  `mistral:mistral-medium-latest`; it must differ from the quiz model, which it is checked
  against.
- `EBB_TEACH_BACKUP`, `EBB_QUIZ_BACKUP`: the model tried when the main one fails (default:
  Mistral, when `MISTRAL_API_KEY` is set).
- `OPENROUTER_API_KEY`: needed when any role names an `openrouter:` model (keys at
  https://openrouter.ai/keys). OpenRouter serves many models through one key.
- `EBB_PRIMARY_MODEL`, `EBB_FALLBACK_MODEL`: the older settings, a bare model name (primary on
  Groq, fallback on Mistral). They still work, as the defaults for the settings above.
- `EBB_SHOW_COSTS` (default `true`): shows the Costs page and its header link.

### The Costs page (admins only)

With `EBB_SHOW_COSTS` on, a signed-in admin (an address in `EBB_ADMIN_EMAILS`) sees a "Costs" link
in the header to a page of totals, a tokens-per-day chart, per-role and per-model health, a
table of the latest calls and anomalies (for example a call far slower than that endpoint's
usual). It shows every user's calls, and the API refuses it to anyone who is not an admin. Costs
are **estimates for a paid plan**: tokens times the price per million that the model's provider
lists. Ebb uses free plans today, so what you really pay is $0; a model on a free
plan is labelled as such. Only Groq `openai/gpt-oss-120b` has a price, read from Groq's page (its
source and date are on the Costs page). A model with no recorded price, such as Mistral's
`-latest` models (no Mistral page says which version the alias serves), shows "price unknown"
rather than a guess, and a total that includes one says so.

### The learn phase

The first time you study a concept, the website opens a lesson instead of a question. It is
written in the `/teach-me` format from your notes plus a web search (Tavily, when its key is
set), streams in as it is written, cites its sources and says when something is not in your
notes. It ends with a few "Check yourself" questions that Ebb leaves unanswered until you press
"Answer this for me". You can also ask your own questions on the same page, or tap a "Suggested
next" chip. When you are ready, "I'm ready, quiz me" starts the quiz, which begins with multiple
choice. What you ask in the learn phase never changes your tide or review schedule. A learned
concept's lesson stays under "Read the lesson again" in the left column. The learn phase is on
the website only; the terminal app is unchanged and still starts a concept with a question.

### Add your notes

Put PDF, TXT or MD files in the `notes/` folder at the repo root (Docker sees it as
`notes/`), then:

```bash
docker compose run --rm ebb new "Computer Networks" --notes notes/lecture1.pdf   # a subject from notes
docker compose run --rm ebb add notes/lecture2.pdf "Computer Networks"           # more notes later
docker compose run --rm ebb status "Computer Networks"                           # lists its sources
```

On the website, add notes while creating a subject or later with "Upload notes". Without Docker,
pass any path (`uv run ebb add ~/lecture2.pdf`). Limits: PDF, TXT or MD,
20 MB per file, 5 files per subject; scanned (image-only) PDFs are refused, so export a text
PDF. Don't upload sensitive documents: the files' text is sent to an AI model (Groq, or
Mistral when Groq fails) to find concepts, write questions and cite answers.

Questions drawn from your notes show a citation with a quote and page. If a question cannot be
tied to your notes, it is marked as general knowledge.

### Disputes

If a short-answer grade looks wrong, press "Dispute grade" on the website, or type `d` at the
next prompt in the terminal. Pick a
reason, optionally explain, and Ebb re-checks the answer with a stricter grader. The result can
change the grade, void the answer (it stops counting) or uphold it.

### Grading eval

How often does the grader agree with the label of a case? From `backend/`:

```bash
cd backend
uv run ebb eval build    # a writer model (Mistral) generates labelled cases; --force to rebuild
uv run ebb eval run      # the primary model (Groq) grades them; writes a dated report
```

The labels are generated by a model, not written by a person, so the score measures agreement
with that generator, not with a teacher. The target is 90%. Reports are committed under
`backend/evals/results/`. Both commands accept `--dataset`; `eval build` also takes `--notes`
and `--force`, and `eval run` also `--results`. `eval run` retries a case that fails on a rate
limit or an overloaded provider, and counts cases that still fail apart from disagreements.

The committed set (`backend/evals/grading.jsonl`, 50 cases) was written by Groq
`qwen/qwen3.8-27b`, because Mistral, the intended writer, isn't active on the owner's account
yet. Groq `openai/gpt-oss-120b` graded it: the first baseline is **70% (35 of 50)**. Rebuilding
the set needs `MISTRAL_API_KEY`.

For development, with [uv](https://docs.astral.sh/uv/):

```bash
docker compose up -d db           # only the database: the API runs from uv below
cd backend
uv sync
uv run pytest                     # database tests need the compose db
uv run ebb study
uv run ebb serve                  # the API on port 8000; then, in frontend/: npm install && npm run dev
```

The website's checks run from `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`, and
`npm run e2e`, a browser test (Playwright) of onboarding, a lesson, the quiz, the Costs page and
the progress page against a fake tutor, so it needs no database or API key. The first time,
install its browser with `npx playwright install chromium`.

**Try spaced review now:** pretend a week has passed, so every concept whose next review
was within the next 7 days becomes due. The same statement moves the answer history and the
sessions back too, so the progress dashboard and the streak agree:

```bash
# Pretend a week has passed: reviews due within the next 7 days become due now
docker compose exec db psql -U ebb -d ebb -c \
  "update concepts set last_reviewed_at = last_reviewed_at - interval '7 days', next_review_at = next_review_at - interval '7 days' where stage > 0; update attempts set graded_at = graded_at - interval '7 days'; update study_sessions set started_at = started_at - interval '7 days', last_active_at = last_active_at - interval '7 days', ended_at = ended_at - interval '7 days'"
```

To see a web question, answer every question of a concept, then study that concept again in
a later session with `TAVILY_API_KEY` set: when the newly written questions repeat ones you
already answered, Ebb searches and swaps them out. It depends on what the model writes, so it
is not guaranteed on the first try.

## Deploy (Supabase, Render, Vercel)

Online, Ebb is three free services: **Supabase** keeps the database and runs sign-in,
**Render** runs the API (this repo's `backend/` Docker image, described in `render.yaml`), and
**Vercel** serves the website (`frontend/`). The browser talks to the API directly. Do the steps
in this order; sign-in must already work locally ("Set up sign-in" above), with the same
Supabase project.

1. **Database (Supabase).** In the project, open **Connect** and copy the **Session pooler**
   connection string (port 5432), with your database password in place of `[YOUR-PASSWORD]`.
   Not the transaction pooler (port 6543): LangGraph's checkpointer needs prepared statements.
   Not the direct connection either: it is IPv6-only, which Render can't reach. Then, under
   Project Settings, then Data API, turn the **Data API off**: Ebb's API connects to Postgres
   directly and never uses it. (Ebb also turns row-level security on for every table at start-up,
   so the public anon key can read nothing even with the Data API on.) The API creates its
   tables on its first start; the database starts empty.
2. **API (Render).** At https://render.com, choose New, then **Blueprint**, and pick this repo.
   Render reads `render.yaml` (free plan, Singapore, next to Supabase, `EBB_TIMEZONE` set to
   `Asia/Dhaka`; change it there) and asks for each secret:
   `DATABASE_URL` (step 1), `GROQ_API_KEY`, `TAVILY_API_KEY`, `SUPABASE_URL`,
   `EBB_ADMIN_EMAILS`, and the optional `MISTRAL_API_KEY` and `OPENROUTER_API_KEY`. For
   `EBB_WEB_ORIGIN` put `http://localhost:3000` for now; step 4 sets the real one. When the deploy
   is live, open `https://<service>.onrender.com/health`: every line should say `ok`. Optional
   settings from the list above (`EBB_DAILY_AI_CALLS`, models) go under the service's
   Environment. On the free plan the API sleeps after 15 minutes without visitors, and
   the next visit waits 30–60 seconds while it wakes.
3. **Website (Vercel).** At https://vercel.com, choose Add New, then Project, import this repo,
   and set **Root Directory** to `frontend`. Under Environment Variables add
   `NEXT_PUBLIC_API_URL` (the Render address, `https://<service>.onrender.com`, no trailing
   slash), `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` (the same values as
   `SUPABASE_URL` and `SUPABASE_ANON_KEY`), and optionally `NEXT_PUBLIC_CONTACT_EMAIL`, the
   address the privacy page gives for deletion requests. Deploy. These values are built into the
   website, so after changing one, redeploy.
4. **Connect them.**
   - Render: set `EBB_WEB_ORIGIN` to the Vercel address, for example `https://ebb.vercel.app`
     (several separated by commas; Vercel's per-branch preview addresses are not included).
   - Supabase, Authentication, then URL Configuration: set the Site URL to the Vercel address
     and add `https://<vercel-address>/auth/callback` to the Redirect URLs. Keep the
     `localhost` entries if you still run Ebb locally.
   - Google Cloud, Google Auth Platform: under Branding, fill in the home page (the Vercel
     address) and the privacy policy (`https://<vercel-address>/privacy`), then under Audience
     **publish** the app so any Google account can sign in, not just test users.
5. **Try it:** open the Vercel address, sign in with Google, add notes, take a lesson, answer a
   question, and (as an admin) open Costs.

Free-tier limits to know (check each service's current terms): Supabase pauses a project after
about a week without activity (resume it from the dashboard) and allows a 500 MB database; Render's
free instance has 512 MB of memory; Groq's free tier limits requests per minute.

## How it works

`ebb study` runs a LangGraph graph: pick the concept most in need of review,
generate a batch of questions, ask one (the graph pauses with `interrupt`),
grade it (multiple choice in code, short answers by the LLM), update the
concept's Leitner stage, then route: teach on a miss, a harder question after a
correct answer, the next concept after two correct in a row. Every routing and
scheduling decision is plain Python with tests; the LLM only writes, grades and
teaches.

Spaced review comes first: `ebb study` greets with how many concepts are due and
reviews the most faded first, then teaches new ones. If the terminal closes or Ebb
crashes mid-session, the next `ebb study` within 24 hours offers to resume at the
same question.

A session runs until you type q. When every concept is learned and nothing is due,
Ebb asks the tutor for more advanced concepts and carries on with those. It never
repeats a question you have already answered.

## What's here

| File | What it is |
|---|---|
| [Ebb — Requirements & System Design.pdf](Ebb%20—%20Requirements%20&%20System%20Design.pdf) | Requirements, screens, agent graph, database schema and build milestones |
| [ebb-prototype.html](ebb-prototype.html) | Clickable prototype of every screen and system state, with mock data (open in a browser) |
| [docs/plan-reviews.md](docs/plan-reviews.md) | Design and engineering reviews of the plan, with the amendments they made |

## Planned stack

LangGraph + LangChain · Groq (primary) with a Mistral fallback · Tavily web search ·
FastAPI · Supabase Postgres, Auth and Storage · Postgres full-text search · Next.js with
CSS Modules (fonts: Newsreader and IBM Plex, as in the prototype). Free tiers throughout.
