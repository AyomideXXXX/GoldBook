-- GoldBook WhatsApp practice bot.
-- Students practise and take challenges by text message. A phone can be linked to a
-- GoldBook account with a short code from the Profile page, so answers count in the
-- Revisitor and on challenge leaderboards. Only the Flask API touches these tables.

create table if not exists public.whatsapp_users (
  phone text primary key,
  user_id uuid references public.profiles(id) on delete set null,
  display_name text,
  state jsonb not null default '{}'::jsonb,
  answered_count integer not null default 0,
  correct_count integer not null default 0,
  linked_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index if not exists whatsapp_users_user_idx on public.whatsapp_users(user_id) where user_id is not null;

create table if not exists public.whatsapp_link_codes (
  code text primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  expires_at timestamptz not null default now() + interval '15 minutes'
);

-- Meta can deliver the same message twice; remember ids we have already handled.
create table if not exists public.whatsapp_seen_messages (
  message_id text primary key,
  seen_at timestamptz not null default now()
);

alter table public.whatsapp_users enable row level security;
alter table public.whatsapp_link_codes enable row level security;
alter table public.whatsapp_seen_messages enable row level security;
revoke all on public.whatsapp_users, public.whatsapp_link_codes, public.whatsapp_seen_messages from anon, authenticated;

-- Show the GoldBook name in practice test descriptions that were seeded as "Greenbook".
update public.practice_tests set description = replace(description, 'Greenbook', 'GoldBook') where description like '%Greenbook%';
