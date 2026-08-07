-- Greenbook Row Level Security and role authorization

-- The private schema is not exposed through the API, but authenticated users need
-- execute access because RLS policies call these security-definer helpers.
grant usage on schema private to authenticated;

create or replace function private.current_role()
returns public.app_role
language sql
stable
security definer
set search_path = public
as $$
  select coalesce((select role from public.profiles where id = (select auth.uid())), 'student'::public.app_role);
$$;

create or replace function private.is_educator()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select (select private.current_role()) in ('educator'::public.app_role, 'admin'::public.app_role);
$$;

create or replace function private.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select (select private.current_role()) = 'admin'::public.app_role;
$$;

create or replace function private.manages_class(target_class uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.classes c
    where c.id = target_class
      and (c.educator_id = (select auth.uid()) or (select private.is_admin()))
  );
$$;

create or replace function private.shares_class_with_student(target_student uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1
    from public.classes c
    join public.class_memberships cm on cm.class_id = c.id and cm.status = 'active'
    where cm.student_id = target_student
      and (c.educator_id = (select auth.uid()) or (select private.is_admin()))
  );
$$;

create or replace function public.join_class(class_code text)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  target uuid;
begin
  if (select auth.uid()) is null then
    raise exception 'Authentication required';
  end if;
  if (select private.current_role()) <> 'student'::public.app_role then
    raise exception 'Only student accounts can join classes';
  end if;
  select id into target from public.classes
  where upper(code) = upper(trim(class_code)) and is_active = true;
  if target is null then
    raise exception 'Class code not found';
  end if;
  insert into public.class_memberships(class_id, student_id, status)
  values (target, (select auth.uid()), 'active')
  on conflict (class_id, student_id) do update set status = 'active';
  return target;
end;
$$;

grant execute on all functions in schema private to authenticated;
grant usage on schema public to authenticated;
grant usage on type public.app_role, public.assignment_status, public.announcement_status to authenticated;

alter table public.questions enable row level security;
alter table public.practice_tests enable row level security;
alter table public.practice_test_modules enable row level security;
alter table public.practice_test_questions enable row level security;
alter table public.profiles enable row level security;
alter table public.classes enable row level security;
alter table public.class_memberships enable row level security;
alter table public.assessment_results enable row level security;
alter table public.question_attempts enable row level security;
alter table public.assignments enable row level security;
alter table public.assignment_submissions enable row level security;
alter table public.announcements enable row level security;
alter table public.educator_sessions enable row level security;
alter table public.saved_schools enable row level security;

-- Revoke broad defaults, then grant only required table/column privileges.
revoke all on all tables in schema public from anon;
revoke all on all tables in schema public from authenticated;
grant select (question_id, test, domain, skill, difficulty, passage, prompt,
  choice_a, choice_b, choice_c, choice_d, source_file, updated_at)
  on public.questions to authenticated;
grant select on public.practice_tests, public.practice_test_modules, public.practice_test_questions to authenticated;
grant select on public.profiles, public.classes, public.class_memberships, public.assessment_results,
  public.question_attempts, public.assignments, public.assignment_submissions, public.announcements,
  public.educator_sessions, public.saved_schools to authenticated;
-- Assessment results, attempts, and submissions are written only by the verified
-- Greenbook server API, preventing clients from forging scores or completion.
grant insert on public.saved_schools to authenticated;
grant update (full_name, school_name, graduation_year, gpa, waec_scores, preferences) on public.profiles to authenticated;
grant insert, update, delete on public.classes, public.class_memberships, public.assignments,
  public.announcements, public.educator_sessions to authenticated;
grant update (notes) on public.saved_schools to authenticated;
grant delete on public.saved_schools to authenticated;
grant usage, select on all sequences in schema public to authenticated;
grant execute on function public.join_class(text) to authenticated;

-- Shared academic content.
create policy questions_authenticated_read on public.questions for select to authenticated using (true);
create policy practice_tests_authenticated_read on public.practice_tests for select to authenticated using (is_active);
create policy practice_modules_authenticated_read on public.practice_test_modules for select to authenticated using (true);
create policy practice_questions_authenticated_read on public.practice_test_questions for select to authenticated using (true);

-- Profiles: own profile, or an educator's enrolled students.
create policy profiles_read on public.profiles for select to authenticated
using (
  id = (select auth.uid())
  or (select private.shares_class_with_student(id))
  or (select private.is_admin())
);
create policy profiles_update_own on public.profiles for update to authenticated
using (id = (select auth.uid()))
with check (id = (select auth.uid()));

-- Classes and memberships.
create policy classes_read on public.classes for select to authenticated
using (
  educator_id = (select auth.uid())
  or exists (select 1 from public.class_memberships cm where cm.class_id = id and cm.student_id = (select auth.uid()) and cm.status = 'active')
  or (select private.is_admin())
);
create policy classes_manage on public.classes for all to authenticated
using (educator_id = (select auth.uid()) or (select private.is_admin()))
with check ((select private.is_educator()) and (educator_id = (select auth.uid()) or (select private.is_admin())));

create policy memberships_read on public.class_memberships for select to authenticated
using (
  student_id = (select auth.uid())
  or (select private.manages_class(class_id))
  or (select private.is_admin())
);
create policy memberships_manage on public.class_memberships for all to authenticated
using ((select private.manages_class(class_id)) or (select private.is_admin()))
with check ((select private.manages_class(class_id)) or (select private.is_admin()));

-- Personal results and attempts; educators can read their enrolled students.
create policy results_read on public.assessment_results for select to authenticated
using (
  user_id = (select auth.uid())
  or (select private.shares_class_with_student(user_id))
  or (select private.is_admin())
);
create policy results_insert_own on public.assessment_results for insert to authenticated
with check (user_id = (select auth.uid()));

create policy attempts_read on public.question_attempts for select to authenticated
using (
  user_id = (select auth.uid())
  or (select private.shares_class_with_student(user_id))
  or (select private.is_admin())
);
create policy attempts_insert_own on public.question_attempts for insert to authenticated
with check (user_id = (select auth.uid()));

-- Assignments and submissions.
create policy assignments_read on public.assignments for select to authenticated
using (
  educator_id = (select auth.uid())
  or (select private.is_admin())
  or (
    published = true
    and (class_id is null or exists (
      select 1 from public.class_memberships cm
      where cm.class_id = assignments.class_id
        and cm.student_id = (select auth.uid())
        and cm.status = 'active'
    ))
  )
);
create policy assignments_manage on public.assignments for all to authenticated
using (educator_id = (select auth.uid()) or (select private.is_admin()))
with check ((select private.is_educator()) and (educator_id = (select auth.uid()) or (select private.is_admin())) and (class_id is null or (select private.manages_class(class_id))));

create policy submissions_read on public.assignment_submissions for select to authenticated
using (
  student_id = (select auth.uid())
  or exists (
    select 1 from public.assignments a
    where a.id = assignment_id
      and (a.educator_id = (select auth.uid()) or (select private.is_admin()))
  )
);
create policy submissions_insert_own on public.assignment_submissions for insert to authenticated
with check (
  student_id = (select auth.uid())
  and exists (
    select 1 from public.assignments a
    where a.id = assignment_id and a.published = true and a.status = 'active'
      and (a.class_id is null or exists (
        select 1 from public.class_memberships cm
        where cm.class_id = a.class_id and cm.student_id = (select auth.uid()) and cm.status = 'active'
      ))
  )
);

-- Announcements.
create policy announcements_read on public.announcements for select to authenticated
using (
  educator_id = (select auth.uid())
  or (select private.is_admin())
  or (
    status = 'published'
    and coalesce(publish_at, created_at) <= now()
    and audience in ('all', 'students')
    and (class_id is null or exists (
      select 1 from public.class_memberships cm
      where cm.class_id = announcements.class_id
        and cm.student_id = (select auth.uid())
        and cm.status = 'active'
    ))
  )
);
create policy announcements_manage on public.announcements for all to authenticated
using (educator_id = (select auth.uid()) or (select private.is_admin()))
with check ((select private.is_educator()) and (educator_id = (select auth.uid()) or (select private.is_admin())) and (class_id is null or (select private.manages_class(class_id))));

-- Educator sessions are educator-only.
create policy sessions_read on public.educator_sessions for select to authenticated
using (educator_id = (select auth.uid()) or (select private.is_admin()));
create policy sessions_manage on public.educator_sessions for all to authenticated
using (educator_id = (select auth.uid()) or (select private.is_admin()))
with check ((select private.is_educator()) and (educator_id = (select auth.uid()) or (select private.is_admin())) and (class_id is null or (select private.manages_class(class_id))));

-- Saved ScholarFind schools are private to the student.
create policy saved_schools_own on public.saved_schools for all to authenticated
using (user_id = (select auth.uid()))
with check (user_id = (select auth.uid()));
