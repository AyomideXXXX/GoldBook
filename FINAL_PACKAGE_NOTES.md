# Greenbook Final Package Notes

This package is the polished Supabase/PostgreSQL + Vercel build.

## Final fixes included

- Protected pages no longer paint the old static/demo state while Supabase restores the signed-in account. A short Greenbook loading screen is shown instead.
- The educator Workspace link and Dashboard educator-workspace card are hidden in raw HTML and only revealed after an educator/admin role is resolved. Student accounts never receive that Workspace UI.
- Supabase runtime configuration and the last resolved account profile are safely cached in the browser for faster page-to-page navigation and new tabs. Backend authorization remains authoritative.
- Repeated browser-side `getSession()` calls were removed from normal authenticated API requests.
- The backend reuses one PostgreSQL connection per Flask request instead of opening separate remote connections for auth/profile lookup and endpoint work.
- Supabase user verification has a short bounded server cache to remove duplicate network checks during rapid navigation.
- Practice Test catalog startup is one authenticated request instead of three. Opening a full test uses fewer database round-trips, and likely test payloads are warmed/cached after the catalog appears.
- ScholarFind reuses the already-restored account profile and lets the static school dataset use normal browser caching.
- Desmos connection hints and idle preloading reduce the first-open wait without opening the calculator automatically.
- Local setup guidance now explicitly uses stable Python 3.11/3.12.

## If you already configured Supabase

The database schema and seed format did not change for these UI/performance fixes. You do not need to create a new Supabase project, rerun migrations, or reseed the 2,065 questions just because you switched to this package.

Copy your existing private `.env` file into the new `GreenbookSupabase` folder. Do not upload `.env` to GitHub or include it in a Vercel deployment bundle. Add the same environment variables in Vercel Project Settings when deploying.

## Local start

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.


## Educator signup role fix
- Educator invite codes are validated before the Supabase account is created.
- A pending educator claim survives email-verification links that open in a different tab.
- Existing accounts that were mistakenly left as Student can activate educator access from Profile using the valid invite code.
