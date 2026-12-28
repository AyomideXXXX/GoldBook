# GoldBook — Supabase/PostgreSQL + Vercel Edition

This version replaces the local SQLite database and browser-only accounts with a deployable architecture:

- **Supabase Auth** for registration, login, email verification, password recovery, and persistent sessions.
- **Supabase PostgreSQL** for questions, profiles, scores, Revisitor history, ScholarFind data, classes, assignments, submissions, announcements, and educator sessions.
- **Flask** for authenticated APIs and server-side grading.
- **Vercel** for hosting the Flask application and static website.

The original SQLite build is not modified by this package. Keep the earlier ZIP as a backup.

## Included application features

### Students

- Personal dashboard that follows the account across devices.
- Random 40-question diagnostic: 20 English and 20 Math.
- Four full practice tests with 27/27 English modules and 22/22 Math modules.
- Resumable practice-test state saved to PostgreSQL.
- Filterable question bank.
- Revisitor built from the signed-in student's actual missed-question history.
- ScholarFind profile with projected SAT, GPA, WAEC grades, preferences, and saved schools.
- Class joining by code.
- Published assignments, submissions, and announcements.
- Account profile page.

### Friend challenges (new)

- Any student sets a challenge: subject (English, Math or Mixed), difficulty (Easy, Medium, Hard or Mixed), 5–40 questions and a 1–120 minute time limit.
- GoldBook gives it a code (for example `CH-7KX2M9Q`) and an invite link to copy or send on WhatsApp. Challenges stay open for 14 days.
- Everyone who opens the code gets the same questions and the same clock. The clock is kept on the server, so closing the page doesn't pause it, and each person can take a challenge once.
- The server grades every attempt and keeps a leaderboard (most correct, then fastest). Answers that arrive more than 20 seconds after time runs out are marked late and ranked below on-time finishers.
- Results are saved like other activities, and wrong answers feed the Revisitor.
- Needs `migrations/004_challenges.sql` (run `python scripts/migrate.py`, or paste that file into the Supabase SQL Editor).

### WhatsApp practice bot (new)

Students text GoldBook's WhatsApp number to practise with no laptop and very little data:
`PRACTICE`, `PRACTICE MATH HARD`, `REVIEW` (questions they got wrong), a challenge code such as `CH-7KX2M9Q`, `SCORE`, `STOP`.
Each message gets exactly one reply (verdict, short explanation and the next question together).
A student links their phone from **Profile → Practise on WhatsApp**, which gives a code to send as `LINK 123456`; after that their WhatsApp answers count in the Revisitor and on challenge leaderboards.

Setup (once):

1. Run `migrations/005_whatsapp.sql` (or `python scripts/migrate.py`).
2. At developers.facebook.com create an app with the WhatsApp use case. Add a phone number that is **not** already used in the WhatsApp app.
3. In Business Settings → System users, create a system user and generate a permanent token with `whatsapp_business_messaging` and `whatsapp_business_management`.
4. In Vercel add `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET` (App settings → Basic), `WHATSAPP_VERIFY_TOKEN` (a long phrase you make up) and `WHATSAPP_DISPLAY_NUMBER` (e.g. `2348012345678`), then redeploy.
5. In the app's WhatsApp → Configuration, set the callback URL to `https://YOUR-SITE/api/whatsapp/webhook`, paste the same verify token, and subscribe to the `messages` field.

#### Daily questions

Students send `DAILY ON` (English by default; `DAILY MATH`, `DAILY MIXED`, `DAILY OFF`). Vercel Cron (see `vercel.json`) calls `/api/cron/daily-question` at about 07:00 and 18:00 Lagos time; on the free Hobby plan each run can arrive up to an hour late.

- If the student has written to GoldBook in the last 23.5 hours, the question itself is sent (an ordinary message).
- Otherwise the morning run sends the approved template `WHATSAPP_DAILY_TEMPLATE`, and the question follows when they reply GO. The evening run skips them, so nobody gets more than one paid message a day.
- Create the template in WhatsApp Manager → Message templates: name `goldbook_daily_question`, category Marketing, language English, body *"Your GoldBook question of the day is ready. Reply GO to get it, or DAILY OFF to stop these messages."*, with Quick reply buttons **GO** and **DAILY OFF**.
- Add `CRON_SECRET` (any long random text) and `WHATSAPP_DAILY_TEMPLATE=goldbook_daily_question` in Vercel, then run `migrations/006_whatsapp_daily.sql`.

Costs: since 1 October 2026 Meta charges for replies after the first 1,000 service messages per number each month. The bot sends one reply per student message to keep within that.

### Educators

- Protected educator role.
- Classes and class codes.
- Enrolled learner analytics.
- Assignments and submission counts.
- Announcements.
- Scheduled support sessions.
- Access to student-facing assessment tools.

## Data migrated

The PostgreSQL seed contains:

- **2,065 total questions**
- **1,535 Reading and Writing questions** from the supplied JSON files
- **530 generated Greenbook Math demonstration questions**
- **4 full practice tests**, each with 98 questions
- **392 unique practice-test assignments** across all four tests

The generated Math material is original demonstration content and is not official College Board material.

---

# 1. Create the Supabase project

1. Create a Supabase project.
2. Open **Project Settings → API** and copy:
   - Project URL
   - Publishable key, or legacy anon key
   - Secret key/service-role key only when you need the optional bootstrap script
3. Open **Connect** and copy database connection strings.

Use two connection strings:

- `MIGRATION_DATABASE_URL`: direct connection or session pooler on port `5432`.
- `DATABASE_URL`: transaction pooler on port `6543` for Vercel/serverless runtime.

Add `sslmode=require`. URL-encode special characters in the database password.

# 2. Configure local environment variables

Copy the example file:

```powershell
Copy-Item .env.example .env
```

macOS/Linux:

```bash
cp .env.example .env
```

Edit `.env`:

```env
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_REPLACE_ME
DATABASE_URL=postgresql://postgres.YOUR_PROJECT_REF:PASSWORD@REGION.pooler.supabase.com:6543/postgres?sslmode=require
MIGRATION_DATABASE_URL=postgresql://postgres.YOUR_PROJECT_REF:PASSWORD@REGION.pooler.supabase.com:5432/postgres?sslmode=require
SITE_URL=http://127.0.0.1:5000

# Optional, server/admin scripts only:
SUPABASE_SECRET_KEY=sb_secret_REPLACE_ME

# Optional educator self-registration:
EDUCATOR_INVITE_CODE=replace-with-a-long-private-code
```

Never put `SUPABASE_SECRET_KEY` in frontend JavaScript or commit `.env`.

# 3. Install Python dependencies

Windows PowerShell (use stable Python 3.11 or 3.12; do not build this environment with a Python 3.15 beta):

```powershell
py -0p
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
```

If you use Python 3.12 instead, replace `-3.11` with `-3.12`.

macOS/Linux:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

# 4. Create the PostgreSQL schema

```bash
python scripts/migrate.py
```

This applies:

- `001_schema.sql`
- `002_rls.sql`
- `003_user_state.sql`

Applied migrations are tracked in `public.greenbook_schema_migrations`, so the command can be run again safely.

# 5. Import questions and practice tests

```bash
python scripts/seed_data.py
```

Expected output includes:

```text
Questions in PostgreSQL: 2065
  Math: 530
  Reading and Writing: 1535
Practice tests: 4; assigned question slots: 392
Seed completed successfully.
```

# 6. Configure Supabase Auth

In **Authentication → URL Configuration**:

For local development:

```text
Site URL: http://127.0.0.1:5000
Redirect URL: http://127.0.0.1:5000/**
```

After Vercel deployment, add:

```text
https://YOUR-PROJECT.vercel.app/**
```

Set the production Site URL to the final Vercel or custom domain.

Choose whether new accounts must verify their email. For production password reset and verification messages, configure custom SMTP rather than relying on the development sender.

# 7. Optional demo accounts and cohort

Set `SUPABASE_SECRET_KEY`, then run:

```bash
python scripts/bootstrap_demo.py
```

This creates:

```text
Student: student@greenbook.demo / Student123!
Educator: educator@greenbook.demo / Educator123!
```

It also creates a demonstration class, enrolls sample students, and seeds assignments and an announcement.

Do not use these passwords for a real production program.

# 8. Run locally

Windows:

```powershell
.\run_local.bat
```

macOS/Linux:

```bash
./run_local.sh
```

Or, after activating the virtual environment:

```bash
python app.py
```

Open:

```text
http://127.0.0.1:5000
```

# 9. Deploy to Vercel

## Recommended Git workflow

1. Create a private Git repository.
2. Commit this project without `.env`.
3. Import the repository into Vercel.
4. Add these Vercel environment variables:

```text
SUPABASE_URL
SUPABASE_PUBLISHABLE_KEY
DATABASE_URL
SITE_URL
```

Optional:

```text
EDUCATOR_INVITE_CODE
```

`SUPABASE_SECRET_KEY` is not needed by the running website unless you add admin-only server operations. It is primarily used by `bootstrap_demo.py` and should remain server-only.

Set:

```text
SITE_URL=https://YOUR-PROJECT.vercel.app
```

Redeploy after changing environment variables.

## Important database setting

Use the Supabase **transaction pooler** connection for Vercel `DATABASE_URL`. The application disables prepared statements because transaction pooling does not support them reliably.

# 10. Educator provisioning

Normal public signup creates a student profile.

Educator accounts can be created in either of two ways:

1. Run the protected admin/bootstrap workflow using Supabase's secret key.
2. Set `EDUCATOR_INVITE_CODE` and let an authenticated account claim educator access with that private code.

Do not expose the educator invite code in public source control.

# 11. Validation

Run:

```bash
python scripts/validate_project.py
```

The validation checks:

- Question totals and unique IDs
- English/Math counts
- Correct-answer values
- Four practice-test module structures
- 392 unique assigned practice questions
- HTML script references
- Absence of SQLite from the deployed Python project
- Basic SQL dollar-quote balance

JavaScript syntax can also be checked when Node.js is installed:

```bash
for file in public/static/js/*.js; do node --check "$file"; done
```

PowerShell:

```powershell
Get-ChildItem public\static\js\*.js | ForEach-Object { node --check $_.FullName }
```

# Security notes

- Passwords are never stored in Greenbook tables; Supabase Auth manages credentials.
- The Flask API validates each bearer token through Supabase Auth.
- Student and educator permissions are checked by the backend.
- Row Level Security policies provide defense in depth.
- Browser clients are not granted PostgreSQL access to correct answers or rationales.
- Assessment results and assignment submissions are written through the verified server API.
- Greenbook score projections are demonstration estimates, not official SAT score conversions.
- ScholarFind estimates are academic-profile demonstrations, not admissions guarantees.

# Key files

```text
app.py                         Flask API and Vercel entry point
public/                        Static website
migrations/001_schema.sql      PostgreSQL tables, functions, and triggers
migrations/002_rls.sql         Row Level Security and privileges
migrations/003_user_state.sql  Resumable per-user application state
scripts/migrate.py             Migration runner
scripts/seed_data.py           Question/practice-test import
scripts/bootstrap_demo.py      Optional demo accounts and cohort
scripts/validate_project.py    Static data/project validation
data/questions_seed.csv.gz     PostgreSQL question seed
.env.example                   Environment-variable template
vercel.json                    Vercel headers and root redirect
MIGRATION_REPORT.md            Conversion summary
```
#   G o l d B o o k 
 
 
## Question figures (graphs, tables, diagrams)

Questions can carry a `figure` (JSON) that `public/static/js/figures.js` draws as SVG on every question page — no image files. Types: `chart` (lines, curves, scatterplots with a best-fit line), `bar`, `table` and `shape` (triangles, circles, composite rectangles).

- `data/figure_questions.json` — 100 original Math questions with figures, made by `scripts/generate_figure_questions.py`. Every answer is computed from the numbers drawn.
- `data/rebuilt_tables.json` — 26 English data tables rebuilt from the numbers in each question.
- Questions whose graph was lost in the export are kept but marked `hidden`, so they never appear in the bank, diagnostic, challenges, Revisitor or WhatsApp.
- On WhatsApp, tables are sent as text; graph and diagram questions are skipped (or, inside a challenge, the bot says to open them on the website).
- `scripts/build_question_fixes.py` produced migrations 007–009 and the updated seed from the original export (it refuses to run twice on the same seed).
