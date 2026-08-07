# SQLite-to-PostgreSQL migration report

## Converted data

- 2,065 questions exported into `data/questions_seed.csv.gz`.
- 1,535 Reading and Writing questions retained from the supplied JSON data.
- 530 generated Greenbook Math demonstration questions retained.
- Four practice tests retained with 98 questions each:
  - English Module 1: 27
  - English Module 2: 27
  - Math Module 1: 22
  - Math Module 2: 22
- All 392 practice-test question assignments remain unique across the four tests.

## Replaced architecture

The deployed application no longer opens or writes a SQLite file. It uses:

- Supabase Auth for registration, login, email verification, password reset, and persistent sessions.
- PostgreSQL for questions, practice-test definitions, profiles, assessment results, attempts, Revisitor history, ScholarFind profile information, classes, assignments, submissions, announcements, and sessions.
- A Flask API that validates the Supabase bearer token before reading or changing personalized records.
- PostgreSQL Row Level Security as defense in depth for any direct Supabase data access.

## Security decisions

- Public signup creates a student account by default.
- Educator access requires an administrator-created account or `EDUCATOR_INVITE_CODE`.
- Correct answers and rationales are not granted to authenticated browser clients through PostgreSQL.
- Assessment results and assignment submissions can be written only through the verified server API, reducing score-forgery risk.
- The Supabase secret key is used only by the optional bootstrap script and must never be exposed to the browser.

## What remains external

The project is fully converted, but it cannot create your Supabase or Vercel accounts. You must create those projects and set the environment variables described in `README.md`.
