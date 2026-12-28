-- GoldBook friend challenges: one person sets a timed question set, friends take it by code.
-- Only the Flask API reads and writes these tables (it grades on the server), so the
-- browser roles get no direct access and the correct answers never reach the client.

alter table public.assessment_results drop constraint if exists assessment_results_assessment_type_check;
alter table public.assessment_results add constraint assessment_results_assessment_type_check
  check (assessment_type in ('diagnostic', 'practice-test', 'question-bank', 'revisitor', 'assignment', 'challenge'));

create table if not exists public.challenges (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  creator_id uuid not null references public.profiles(id) on delete cascade,
  title text not null,
  subject text not null check (subject in ('English', 'Math', 'Mixed')),
  difficulty text not null check (difficulty in ('Easy', 'Medium', 'Hard', 'Mixed')),
  question_count integer not null check (question_count between 5 and 40),
  time_limit_seconds integer not null check (time_limit_seconds between 60 and 7200),
  question_ids text[] not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '14 days'
);
create index if not exists challenges_creator_idx on public.challenges(creator_id, created_at desc);

create table if not exists public.challenge_attempts (
  id uuid primary key default gen_random_uuid(),
  challenge_id uuid not null references public.challenges(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  started_at timestamptz not null default now(),
  submitted_at timestamptz,
  correct_count integer check (correct_count >= 0),
  total_count integer check (total_count >= 0),
  duration_seconds integer check (duration_seconds >= 0),
  late boolean not null default false,
  result_id uuid references public.assessment_results(id) on delete set null,
  unique (challenge_id, user_id)
);
create index if not exists challenge_attempts_user_idx on public.challenge_attempts(user_id, started_at desc);

alter table public.challenges enable row level security;
alter table public.challenge_attempts enable row level security;
revoke all on public.challenges from anon, authenticated;
revoke all on public.challenge_attempts from anon, authenticated;
