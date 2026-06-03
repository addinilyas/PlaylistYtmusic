create extension if not exists pgcrypto;

create table if not exists public.app_users (
  id uuid primary key default gen_random_uuid(),
  username text unique,
  email text unique,
  password_hash text,
  display_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  last_login_at timestamptz
);

alter table public.app_users add column if not exists username text unique;
alter table public.app_users add column if not exists password_hash text;
alter table public.app_users add column if not exists last_login_at timestamptz;

create table if not exists public.connected_accounts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.app_users(id) on delete cascade,
  provider text not null default 'youtube_music',
  auth_type text not null check (auth_type in ('oauth', 'cookie')),
  account_label text not null,
  youtube_name text,
  youtube_handle text,
  authuser text,
  auth_payload jsonb,
  auth_payload_encrypted text,
  is_active boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  last_used_at timestamptz
);

alter table public.connected_accounts add column if not exists auth_payload_encrypted text;
alter table public.connected_accounts alter column auth_payload drop not null;

create table if not exists public.drafts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.app_users(id) on delete cascade,
  source_title text not null,
  classification_note text,
  tracks jsonb not null,
  status text not null default 'draft' check (status in ('draft', 'published', 'cancelled')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.pending_connections (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.app_users(id) on delete cascade,
  payload_encrypted text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.playlist_jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.app_users(id) on delete cascade,
  draft_id uuid references public.drafts(id) on delete set null,
  status text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  result jsonb,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  finished_at timestamptz
);

create index if not exists connected_accounts_user_id_idx
  on public.connected_accounts(user_id);
create index if not exists connected_accounts_active_idx
  on public.connected_accounts(user_id, is_active);
create index if not exists drafts_user_id_idx
  on public.drafts(user_id);
create index if not exists pending_connections_user_id_idx
  on public.pending_connections(user_id);
create index if not exists playlist_jobs_user_id_idx
  on public.playlist_jobs(user_id);
