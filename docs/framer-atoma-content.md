# Framer Atoma Content Kit

Gunakan file ini untuk mengubah template Atoma menjadi landing page Playlist Curator. Framer tetap menjadi front-end/marketing site, sedangkan aplikasi Flask tetap berjalan di URL app terpisah.

## Link Utama

- Landing page Framer: `https://domainkamu.com`
- Aplikasi Flask: `https://app.domainkamu.com`
- CTA utama: `Mulai Rapikan Playlist`
- CTA sekunder: `Lihat Demo`

Ganti semua link tombol Atoma lama seperti `Start your free trial`, `Subscribe`, atau `Buy template` menjadi link aplikasi Flask.

## Brand

- Nama produk: `Playlist Curator`
- Tagline pendek: `YouTube Music organizer`
- Footer credit: `addin ilyas fauzan`

## Navigation

Ganti menu Atoma:

- `Home` -> `Home`
- `Features` -> `Fitur`
- `Pricing` -> `Paket`
- `Support` -> `Bantuan`
- Button kanan: `Mulai Sekarang`

Button kanan link ke:

```text
https://app.domainkamu.com
```

## Hero

Eyebrow:

```text
AI Playlist Organizer
```

Headline:

```text
Rapikan playlist YouTube Music tanpa bongkar satu-satu.
```

Subheadline:

```text
Playlist Curator membaca playlist campur aduk, mengelompokkan lagu berdasarkan genre, lalu membantu membuat playlist baru setelah kamu review dan setujui.
```

Primary CTA:

```text
Mulai Rapikan Playlist
```

Secondary CTA:

```text
Coba Demo
```

Small badge:

```text
Local-first prototype - Supabase-ready
```

## Hero Visual Cards

Ganti task cards Atoma menjadi contoh playlist:

Card 1:

```text
Liked Songs
283 lagu campur
```

Card 2:

```text
Indie Pop
NIKI, Laufey, beabadoobee
```

Card 3:

```text
Electronic
ODESZA, M83, Petit Biscuit
```

Card 4:

```text
Classical
Chopin, Debussy, Ravel
```

Mini button:

```text
Review sebelum publish
```

## Features Section

Section eyebrow:

```text
Fitur
```

Section headline:

```text
Dari playlist berantakan jadi rapi dalam satu alur.
```

Section description:

```text
Semua perubahan tetap menunggu persetujuanmu. Aplikasi tidak membuat atau menghapus playlist sebelum kamu menekan tombol final.
```

Feature 1 title:

```text
Genre otomatis
```

Feature 1 text:

```text
Gemini membantu memberi label genre seperti Pop, Rock, Lo-Fi, Electronic, Classical, dan lainnya.
```

Feature 2 title:

```text
Review dulu
```

Feature 2 text:

```text
Nama playlist rekomendasi bisa langsung dipakai atau kamu ubah sendiri sebelum publish.
```

Feature 3 title:

```text
Kelola playlist
```

Feature 3 text:

```text
Buat playlist baru, tambah lagu dari link YouTube, dan hapus playlist langsung dari dashboard.
```

Feature 4 title:

```text
Multi akun
```

Feature 4 text:

```text
Simpan beberapa sesi YouTube Music, pilih akun aktif, dan hapus sesi yang tidak dipakai.
```

Feature 5 title:

```text
Supabase-ready
```

Feature 5 text:

```text
User, draft, dan akun tersimpan bisa berjalan online dengan Supabase/Postgres.
```

Feature 6 title:

```text
Rate limit aman
```

Feature 6 text:

```text
Penambahan lagu dilakukan bertahap dengan jeda agar proses lebih stabil.
```

## How It Works

Eyebrow:

```text
Cara kerja
```

Headline:

```text
3 langkah sebelum playlist baru dibuat.
```

Step 1:

```text
Connect
Hubungkan akun YouTube Music melalui login Google atau cookie manual.
```

Step 2:

```text
Review
Pilih playlist sumber, biarkan AI mengelompokkan lagu, lalu cek nama playlist tujuan.
```

Step 3:

```text
Publish
Setujui hasilnya, lalu aplikasi membuat atau menambahkan lagu ke playlist tujuan.
```

## Testimonial

Quote:

```text
"Daripada mindahin lagu satu-satu, sekarang aku tinggal review genre dan nama playlist. Bagian paling enaknya: tidak ada lagu yang ditambahkan sebelum aku setujui."
```

Name:

```text
Early user
```

Role:

```text
YouTube Music listener
```

## Pricing

Untuk MVP, ganti pricing cards menjadi:

Card Basic:

```text
Local
Gratis
Untuk mencoba di komputer sendiri.
Mode demo
Login akun aplikasi
Rapikan playlist dengan AI
Kelola playlist manual
```

Card Pro:

```text
Online
Coming soon
Untuk akses via web tanpa komputer lokal.
Supabase database
OAuth Google resmi
Multi-user workspace
Deployment cloud
```

Card Custom:

```text
Custom
Hubungi developer
Untuk kebutuhan private tool atau deployment khusus.
Setup domain
Hardening security
Integrasi tambahan
```

## FAQ

Question:

```text
Apakah aplikasi langsung mengubah playlist saya?
```

Answer:

```text
Tidak. Aplikasi menampilkan draft hasil pengelompokan dulu. Playlist baru dibuat atau lagu ditambahkan hanya setelah kamu review dan menyetujui.
```

Question:

```text
Apakah bisa dipakai online?
```

Answer:

```text
Bisa. Backend Flask dapat dideploy ke Render atau Railway, sementara database memakai Supabase.
```

Question:

```text
Kenapa landing page pakai Framer?
```

Answer:

```text
Framer cocok untuk halaman marketing yang cepat, rapi, responsif, dan mudah diedit tanpa mengganggu backend aplikasi.
```

Question:

```text
Apakah perlu akun Gemini?
```

Answer:

```text
Ya, untuk klasifikasi genre otomatis. Jika Gemini belum aktif atau kuota habis, aplikasi masih bisa membaca playlist dan menandai lagu sebagai Perlu Ditinjau.
```

Question:

```text
Apakah bisa mengelola playlist yang sudah ada?
```

Answer:

```text
Bisa. Dashboard menyediakan fitur buat playlist, tambah lagu dari link, dan hapus playlist.
```

## Final CTA

Eyebrow:

```text
Siap mulai?
```

Headline:

```text
Ubah playlist campur jadi koleksi yang rapi.
```

Button:

```text
Mulai Rapikan Playlist
```

Button link:

```text
https://app.domainkamu.com
```

## Notes Untuk Framer Editor

1. Ubah semua CTA lama ke URL aplikasi Flask.
2. Jangan embed Flask app penuh di iframe untuk login/dashboard. Lebih aman buka app di URL/subdomain sendiri.
3. Framer untuk landing page, Flask untuk aplikasi utama.
4. Pakai custom domain seperti:
   - `domainkamu.com` untuk Framer.
   - `app.domainkamu.com` untuk Flask.
5. Setelah app Flask punya URL deploy, replace placeholder `https://app.domainkamu.com`.
