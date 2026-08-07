-- Per-user resumable UI state (for example in-progress practice tests).
create table if not exists public.user_state (
  user_id uuid not null references public.profiles(id) on delete cascade,
  state_key text not null,
  payload jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (user_id, state_key)
);

alter table public.user_state enable row level security;
revoke all on public.user_state from anon, authenticated;
grant select, insert, update, delete on public.user_state to authenticated;

create policy user_state_own on public.user_state for all to authenticated
using (user_id = (select auth.uid()))
with check (user_id = (select auth.uid()));
