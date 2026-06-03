# Framer Atoma Setup Guide

Panduan ini untuk menyesuaikan template Atoma menjadi landing page Playlist Curator.

## Konsep

- Framer dipakai untuk landing page yang bagus dan mudah diedit.
- Flask tetap dipakai untuk aplikasi utama: login YouTube Music, pilih playlist, review genre, publish playlist, dan kelola playlist.
- Supabase tetap dipakai untuk database online.

## Struktur URL Yang Disarankan

```text
https://domainkamu.com
```

Untuk landing page Framer.

```text
https://app.domainkamu.com
```

Untuk aplikasi Flask.

Kalau URL aplikasi Flask belum siap, pakai placeholder dulu di Framer:

```text
https://app.domainkamu.com
```

Nanti diganti setelah deploy.

## Urutan Edit Di Framer

1. Buka project Atoma di Framer.
2. Ganti brand/logo menjadi `Playlist Curator`.
3. Ganti navigasi:
   - `Features` menjadi `Fitur`
   - `Pricing` menjadi `Paket`
   - `Support` menjadi `Bantuan`
   - tombol kanan menjadi `Mulai Sekarang`
4. Ganti hero section dengan teks dari file:

```text
docs/framer-atoma-content.md
```

5. Ganti kartu visual Atoma menjadi contoh playlist:
   - `Liked Songs`
   - `Indie Pop`
   - `Electronic`
   - `Classical`
6. Ganti section fitur menjadi fitur aplikasi Playlist Curator.
7. Ganti pricing section menjadi:
   - `Local`
   - `Online`
   - `Custom`
8. Ganti FAQ sesuai file content kit.
9. Arahkan semua CTA utama ke aplikasi Flask:

```text
https://app.domainkamu.com
```

## Tombol Yang Perlu Diubah Link-nya

- `Mulai Sekarang`
- `Mulai Rapikan Playlist`
- `Coba Demo`
- CTA bagian pricing
- CTA bagian final bawah halaman

## Yang Tidak Perlu Dipindah Ke Framer

Jangan pindahkan halaman ini ke Framer:

- halaman connect YouTube Music
- halaman sources
- halaman review
- halaman kelola playlist
- proses publish playlist
- login aplikasi

Bagian itu tetap lebih cocok di Flask karena butuh session, database, dan akses YouTube Music.

## Catatan Deployment

Sebelum Framer diarahkan ke app online, aplikasi Flask perlu dideploy dulu ke layanan seperti Render, Railway, Fly.io, atau VPS.

Environment variable yang penting untuk app Flask:

```text
DATABASE_URL
APP_ENCRYPTION_KEY
FLASK_SECRET_KEY
GEMINI_API_KEYS
GEMINI_MODEL
YTMUSIC_OAUTH_CLIENT_ID
YTMUSIC_OAUTH_CLIENT_SECRET
```

Jangan taruh secret ini di Framer. Framer hanya butuh link aplikasi.
