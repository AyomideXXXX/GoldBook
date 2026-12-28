-- Daily WhatsApp questions: students who send DAILY ON get a question in the morning and
-- another in the evening. last_inbound_at tracks WhatsApp's 24-hour reply window, inside
-- which GoldBook can send ordinary messages; outside it, a paid approved template is needed.

alter table public.whatsapp_users add column if not exists daily_opt_in boolean not null default false;
alter table public.whatsapp_users add column if not exists daily_subject text not null default 'Reading and Writing'
  check (daily_subject in ('Reading and Writing', 'Math', 'Mixed'));
alter table public.whatsapp_users add column if not exists last_inbound_at timestamptz;
alter table public.whatsapp_users add column if not exists last_daily_slot text;
create index if not exists whatsapp_users_daily_idx on public.whatsapp_users(daily_opt_in) where daily_opt_in;
