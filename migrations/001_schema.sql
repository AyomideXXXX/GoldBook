-- Greenbook PostgreSQL / Supabase schema
-- Run in the Supabase SQL editor or with psql using the direct/session connection.

create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;

create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

DO $$ BEGIN
  create type public.app_role as enum ('student', 'educator', 'admin');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
  create type public.assignment_status as enum ('draft', 'active', 'closed');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
  create type public.announcement_status as enum ('draft', 'scheduled', 'published');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

create table if not exists public.questions (
  question_id text primary key,
  test text not null check (test in ('Reading and Writing', 'Math')),
  domain text not null,
  skill text not null,
  difficulty text not null check (difficulty in ('Easy', 'Medium', 'Hard')),
  passage text not null default '',
  prompt text not null,
  choice_a text not null,
  choice_b text not null,
  choice_c text not null,
  choice_d text not null,
  correct_answer text not null check (correct_answer in ('A', 'B', 'C', 'D')),
  rationale text not null,
  source_file text,
  raw_json jsonb,
  updated_at timestamptz not null default now()
);

create index if not exists questions_filter_idx
  on public.questions (test, difficulty, domain, skill);
create index if not exists questions_test_domain_idx
  on public.questions (test, domain);

create table if not exists public.practice_tests (
  id integer primary key,
  title text not null,
  description text not null default '',
  total_questions integer not null check (total_questions > 0),
  max_score integer not null default 1600,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.practice_test_modules (
  id bigint generated always as identity primary key,
  practice_test_id integer not null references public.practice_tests(id) on delete cascade,
  module_key text not null,
  section text not null check (section in ('English', 'Math')),
  title text not null,
  question_count integer not null check (question_count > 0),
  recommended_minutes integer not null check (recommended_minutes > 0),
  module_order smallint not null,
  unique (practice_test_id, module_key),
  unique (practice_test_id, module_order)
);

create table if not exists public.practice_test_questions (
  module_id bigint not null references public.practice_test_modules(id) on delete cascade,
  question_id text not null references public.questions(question_id) on delete restrict,
  question_order smallint not null,
  primary key (module_id, question_order),
  unique (module_id, question_id)
);

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text,
  full_name text not null default '',
  role public.app_role not null default 'student',
  school_name text,
  graduation_year integer check (graduation_year between 2020 and 2100),
  gpa numeric(3,2) check (gpa between 0 and 4),
  waec_scores jsonb not null default '{}'::jsonb,
  projected_english integer check (projected_english between 200 and 800),
  projected_math integer check (projected_math between 200 and 800),
  preferences jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists profiles_role_idx on public.profiles(role);

create table if not exists public.classes (
  id uuid primary key default gen_random_uuid(),
  educator_id uuid not null references public.profiles(id) on delete cascade,
  name text not null,
  code text not null unique,
  description text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists classes_educator_idx on public.classes(educator_id);

create table if not exists public.class_memberships (
  class_id uuid not null references public.classes(id) on delete cascade,
  student_id uuid not null references public.profiles(id) on delete cascade,
  status text not null default 'active' check (status in ('active', 'inactive')),
  joined_at timestamptz not null default now(),
  primary key (class_id, student_id)
);
create index if not exists class_memberships_student_idx on public.class_memberships(student_id);

create table if not exists public.assessment_results (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  assessment_type text not null check (assessment_type in ('diagnostic', 'practice-test', 'question-bank', 'revisitor', 'assignment')),
  title text not null,
  correct_count integer not null default 0 check (correct_count >= 0),
  total_count integer not null default 0 check (total_count >= 0),
  percentage numeric(5,2) not null default 0 check (percentage between 0 and 100),
  english_score integer check (english_score between 200 and 800),
  math_score integer check (math_score between 200 and 800),
  total_score integer check (total_score between 400 and 1600),
  duration_seconds integer check (duration_seconds >= 0),
  metadata jsonb not null default '{}'::jsonb,
  completed_at timestamptz not null default now()
);
create index if not exists assessment_results_user_date_idx on public.assessment_results(user_id, completed_at desc);
create index if not exists assessment_results_type_idx on public.assessment_results(user_id, assessment_type);

create table if not exists public.question_attempts (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  result_id uuid references public.assessment_results(id) on delete cascade,
  question_id text not null references public.questions(question_id) on delete restrict,
  selected_answer text check (selected_answer in ('A', 'B', 'C', 'D')),
  correct boolean not null,
  activity_type text not null,
  attempted_at timestamptz not null default now()
);
create index if not exists question_attempts_user_date_idx on public.question_attempts(user_id, attempted_at desc);
create index if not exists question_attempts_user_question_idx on public.question_attempts(user_id, question_id, attempted_at desc);

create table if not exists public.assignments (
  id uuid primary key default gen_random_uuid(),
  educator_id uuid not null references public.profiles(id) on delete cascade,
  class_id uuid references public.classes(id) on delete cascade,
  title text not null,
  assignment_type text not null,
  section text not null default 'Both',
  difficulty text not null default 'Mixed',
  topic text not null default 'All domains',
  question_count integer not null default 1 check (question_count between 1 and 200),
  due_at timestamptz,
  status public.assignment_status not null default 'draft',
  published boolean not null default false,
  instructions text not null default '',
  route text not null default 'question-bank.html',
  code text not null unique,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists assignments_educator_idx on public.assignments(educator_id, created_at desc);
create index if not exists assignments_class_idx on public.assignments(class_id, due_at);

create table if not exists public.assignment_submissions (
  id uuid primary key default gen_random_uuid(),
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  student_id uuid not null references public.profiles(id) on delete cascade,
  result_id uuid references public.assessment_results(id) on delete set null,
  status text not null default 'submitted' check (status in ('submitted', 'reviewed')),
  submitted_at timestamptz not null default now(),
  feedback text,
  unique (assignment_id, student_id)
);
create index if not exists assignment_submissions_student_idx on public.assignment_submissions(student_id, submitted_at desc);

create table if not exists public.announcements (
  id uuid primary key default gen_random_uuid(),
  educator_id uuid not null references public.profiles(id) on delete cascade,
  class_id uuid references public.classes(id) on delete cascade,
  title text not null,
  body text not null,
  audience text not null default 'all' check (audience in ('all', 'students', 'educators')),
  status public.announcement_status not null default 'draft',
  pinned boolean not null default false,
  publish_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists announcements_class_date_idx on public.announcements(class_id, publish_at desc);
create index if not exists announcements_educator_idx on public.announcements(educator_id, created_at desc);

create table if not exists public.educator_sessions (
  id uuid primary key default gen_random_uuid(),
  educator_id uuid not null references public.profiles(id) on delete cascade,
  class_id uuid references public.classes(id) on delete cascade,
  title text not null,
  focus text not null default '',
  starts_at timestamptz not null,
  duration_minutes integer not null default 60 check (duration_minutes between 5 and 480),
  format text not null default 'In person',
  notes text not null default '',
  status text not null default 'scheduled' check (status in ('scheduled', 'completed', 'cancelled')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists educator_sessions_educator_date_idx on public.educator_sessions(educator_id, starts_at);

create table if not exists public.saved_schools (
  user_id uuid not null references public.profiles(id) on delete cascade,
  school_id text not null,
  notes text not null default '',
  saved_at timestamptz not null default now(),
  primary key (user_id, school_id)
);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

DO $$ BEGIN
  create trigger profiles_set_updated_at before update on public.profiles
  for each row execute function public.set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  create trigger classes_set_updated_at before update on public.classes
  for each row execute function public.set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  create trigger assignments_set_updated_at before update on public.assignments
  for each row execute function public.set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  create trigger announcements_set_updated_at before update on public.announcements
  for each row execute function public.set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
  create trigger educator_sessions_set_updated_at before update on public.educator_sessions
  for each row execute function public.set_updated_at();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  requested_role public.app_role := 'student';
begin
  if coalesce(new.raw_app_meta_data ->> 'role', '') in ('student', 'educator', 'admin') then
    requested_role := (new.raw_app_meta_data ->> 'role')::public.app_role;
  end if;
  insert into public.profiles (id, email, full_name, role)
  values (
    new.id,
    new.email,
    coalesce(new.raw_user_meta_data ->> 'full_name', split_part(coalesce(new.email, ''), '@', 1)),
    requested_role
  )
  on conflict (id) do update set email = excluded.email;
  return new;
end;
$$;

DO $$ BEGIN
  create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

create or replace function public.handle_auth_user_update()
returns trigger
language plpgsql
security definer
set search_path = public, auth
as $$
begin
  update public.profiles
  set email = new.email,
      full_name = coalesce(nullif(new.raw_user_meta_data ->> 'full_name', ''), full_name)
  where id = new.id;
  return new;
end;
$$;

DO $$ BEGIN
  create trigger on_auth_user_updated
  after update of email, raw_user_meta_data on auth.users
  for each row execute function public.handle_auth_user_update();
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
