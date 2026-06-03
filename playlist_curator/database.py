from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


SCHEMA_SQL = """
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
"""


@dataclass
class Database:
    url: str

    def connect(self):
        return psycopg.connect(
            self.url,
            row_factory=dict_row,
            autocommit=False,
            prepare_threshold=None,
        )

    def ensure_schema(self) -> None:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
            conn.commit()


class CryptoBox:
    def __init__(self, key: str):
        if not key:
            raise RuntimeError("APP_ENCRYPTION_KEY wajib diisi saat DATABASE_URL aktif.")
        self.fernet = Fernet(key.encode("utf-8"))

    @staticmethod
    def generate_key() -> str:
        return Fernet.generate_key().decode("utf-8")

    def encrypt_text(self, value: str) -> str:
        return self.fernet.encrypt(value.encode("utf-8")).decode("utf-8")

    def decrypt_text(self, value: str) -> str:
        try:
            return self.fernet.decrypt(value.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise RuntimeError("Data terenkripsi tidak bisa dibuka. Periksa APP_ENCRYPTION_KEY.") from exc

    def encrypt_json(self, payload: dict[str, Any]) -> str:
        return self.encrypt_text(json.dumps(payload, ensure_ascii=True))

    def decrypt_json(self, value: str) -> dict[str, Any]:
        return json.loads(self.decrypt_text(value))


__all__ = ["CryptoBox", "Database", "Jsonb"]
