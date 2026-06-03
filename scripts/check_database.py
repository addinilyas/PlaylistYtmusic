import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playlist_curator.database import Database


def main():
    load_dotenv(".env")
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL belum diisi di .env")

    Database(database_url).ensure_schema()

    with psycopg.connect(database_url, connect_timeout=15, prepare_threshold=None) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                select table_name
                from information_schema.tables
                where table_schema = 'public'
                  and table_name in (
                    'app_users',
                    'connected_accounts',
                    'drafts',
                    'pending_connections',
                    'playlist_jobs'
                  )
                order by table_name
                """
            )
            tables = [row[0] for row in cursor.fetchall()]

    print("Database tersambung.")
    print("Tabel ditemukan:", ", ".join(tables) if tables else "belum ada")


if __name__ == "__main__":
    main()
