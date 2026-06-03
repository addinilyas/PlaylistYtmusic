# Playlist Curator for YouTube Music

MVP website lokal untuk merapikan playlist YouTube Music berdasarkan saran genre. Sistem membaca playlist sumber, meminta Gemini mengelompokkan lagu, lalu menampilkan draft. Pengguna dapat memakai nama genre rekomendasi atau menggantinya dengan nama custom sebelum aplikasi membuat playlist privat dan menambahkan lagu.

## Yang Sudah Ada

- Koneksi sesi YouTube Music dengan login Google dari browser yang terdeteksi atau tempel cookie manual.
- Beberapa sesi cookie dapat disimpan, diberi nama, dipilih sebagai akun aktif, diubah namanya, atau dihapus dari halaman koneksi.
- Halaman **Kelola Playlist** untuk membuat playlist, menambahkan lagu dari link YouTube, dan menghapus playlist.
- Sumber `Liked Songs / Liked Videos` dan playlist library lain dari akun pengguna.
- Klasifikasi genre melalui Gemini dengan JSON terstruktur.
- Halaman review dengan nama genre rekomendasi sebagai default dan nama custom opsional.
- Playlist dengan nama yang sudah ada akan digunakan kembali; lagu yang sudah ada dilewati.
- Penambahan lagu bertahap dengan jeda yang dapat dikonfigurasi.
- Mode demo yang aman untuk mencoba seluruh UX tanpa akun.

## Menjalankan Aplikasi

Gunakan PowerShell dari folder proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python run.py
```

Buka [http://127.0.0.1:5000](http://127.0.0.1:5000). Aplikasi hanya bind ke komputer lokal. Coba tombol **Lihat Demo** sebelum menghubungkan akun nyata.

## Login dan Register Aplikasi

Aplikasi sekarang mewajibkan user login sebelum mengakses fitur playlist. Untuk MVP, register dan login cukup memakai username + password:

1. Buka aplikasi.
2. Pilih **Register**.
3. Masukkan username dan password.
4. Setelah register, user langsung login.
5. Setelah login, user bisa menghubungkan akun YouTube Music dan merapikan playlist seperti biasa.

Saat `DATABASE_URL` belum diisi, setiap user memiliki folder cookie dan draft sendiri di bawah `account/users/<user-id>/` dan `data/drafts/users/<user-id>/`, sehingga sesi YouTube Music antar-user tidak bercampur.

Saat `DATABASE_URL` Supabase aktif, user, draft, pending login, dan akun YouTube Music tersimpan di database. Payload akun YouTube Music disimpan dalam kolom terenkripsi memakai `APP_ENCRYPTION_KEY`.

Verifikasi email/OTP sengaja belum diwajibkan supaya MVP tetap simpel. Fitur itu bisa ditambahkan lagi nanti kalau platform sudah mulai ramai.

```dotenv
AUTH_REQUIRED=1
SESSION_IDLE_TIMEOUT_SECONDS=7200
```

Session otomatis logout setelah tidak aktif selama `7200` detik atau 2 jam.

## Menghubungkan Akun YouTube Music

### Opsi 1: Login Google

1. Buka **Hubungkan Akun**.
2. Klik **Login dengan Google**.
3. Kalau OAuth Google sudah dikonfigurasi, aplikasi memakai flow OAuth resmi.
4. Kalau OAuth belum dikonfigurasi pada mode lokal, aplikasi membuka jendela browser khusus sesuai browser yang sedang dipakai bila bisa dideteksi.
4. Login Google seperti biasa di jendela itu.
5. Biarkan halaman aplikasi menunggu; setelah cookie terbaca, aplikasi akan lanjut otomatis ke pilihan channel.
6. Pilih nama channel yang benar dari daftar hasil deteksi.

Catatan: fallback jendela browser khusus hanya cocok untuk aplikasi lokal di komputer user. Pada deploy online, server tidak bisa membuka atau membaca cookie browser milik pengunjung. Untuk deploy online, isi `YTMUSIC_OAUTH_CLIENT_ID` dan `YTMUSIC_OAUTH_CLIENT_SECRET`.

Browser tidak mengizinkan aplikasi lokal membaca cookie YouTube Music langsung melalui redirect lintas-domain. Karena itu aplikasi membuka jendela browser khusus yang dikendalikan app, lalu membaca cookie dari sesi login di jendela tersebut. Cara ini lebih stabil daripada membaca database cookie Chrome utama yang kadang terkunci oleh Windows.

Dependency untuk mode login browser lokal ada di `requirements-dev.txt`. Vercel hanya memakai `requirements.txt`, karena server online tidak dapat membuka browser lokal milik user.

### Opsi 2: Cookie Manual

1. Buka **Hubungkan Akun**.
2. Buka YouTube Music yang sudah login dan salin cookie sesi untuk `music.youtube.com`.
3. Pastikan teks cookie memuat `__Secure-3PAPISID`.
4. Isi nama akun jika ingin memberi label khusus, lalu tempel satu baris cookie pada form.
5. Klik **Deteksi dari Cookie Manual**.
6. Pilih nama channel yang benar dari daftar hasil deteksi.

Saat lokal tanpa Supabase, setiap cookie yang telah dipilih disimpan dalam file terpisah di `account/profiles/`, sementara `account/accounts.json` hanya mencatat nama akun, identitas channel yang terdeteksi, dan akun aktif. Cookie yang belum dipilih disimpan sementara di `account/pending/` lalu dihapus setelah dipilih atau dibatalkan.

Saat Supabase aktif, akun YouTube Music disimpan di tabel `connected_accounts` dan payload auth disimpan di `auth_payload_encrypted`. Pending cookie disimpan sementara di `pending_connections` dalam bentuk terenkripsi.

Instalasi lama yang memiliki `account/browser.json` akan dimigrasikan otomatis menjadi profil bernama `Akun tersimpan sebelumnya`.

Catatan: metode cookie tersedia untuk prototipe pribadi karena cepat dicoba, tetapi `ytmusicapi 1.12.0` menandainya deprecated.

## Mengaktifkan Klasifikasi Gemini

Tambahkan API key Gemini pada `.env`:

```dotenv
GEMINI_API_KEY=api-key-anda
GEMINI_MODEL=gemini-2.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-2.5-flash
GEMINI_BATCH_SIZE=100
```

Klasifikasi mencoba model utama dahulu lalu model cadangan ketika model utama mencapai batas kuota. `GEMINI_BATCH_SIZE=100` mengurangi banyaknya request; misalnya playlist 50 lagu memerlukan satu permintaan klasifikasi. Batas Gemini API dihitung per Google Cloud project dan model, bukan per API key, sehingga menambah key dari project yang sama tidak menambah kuota.

Langganan Gemini pada aplikasi konsumen tidak otomatis mengaktifkan paid tier Gemini API. Untuk batas API lebih tinggi, aktifkan Cloud Billing pada project API di Google AI Studio. Jika key belum diisi atau seluruh model mencapai rate limit, playlist nyata tetap dapat dibaca tetapi lagu yang belum diklasifikasi masuk kategori `Perlu Ditinjau` agar user dapat melanjutkan secara manual atau mencoba kembali setelah kuota tersedia.

## Database Online Supabase

Untuk deploy online, simpan connection string Supabase/Postgres di `.env`:

```dotenv
DATABASE_URL=postgresql://postgres.project-ref:password@region.pooler.supabase.com:6543/postgres
APP_ENCRYPTION_KEY=fernet-key-untuk-enkripsi-payload
```

Pada Vercel, `DATABASE_URL` dan `APP_ENCRYPTION_KEY` wajib diisi di **Project Settings -> Environment Variables**. Jika belum diisi, halaman register/login akan menolak dengan pesan bahwa database online belum dikonfigurasi, karena Vercel tidak dapat menyimpan user ke file lokal.

Schema awal ada di `supabase_schema.sql`, tetapi aplikasi juga menjalankan schema otomatis saat start. Setelah `DATABASE_URL` dan `APP_ENCRYPTION_KEY` diisi, cek koneksi dan tabel dengan:

```powershell
.\.venv\Scripts\python scripts\check_database.py
```

Tabel yang dipakai:

- `app_users`: akun login aplikasi.
- `connected_accounts`: akun YouTube Music yang tersimpan.
- `pending_connections`: cookie sementara saat memilih channel.
- `drafts`: hasil analisis playlist sebelum dipublish.
- `playlist_jobs`: cadangan untuk job async/riwayat publish.

Untuk deploy online Flask, gunakan start command:

```bash
gunicorn run:app
```

## Rate Limiting dan Perilaku Publish

Secara default aplikasi menunggu `1.5` detik setelah membuat playlist atau menambahkan satu batch lagu. Ubah bila diperlukan:

```dotenv
YTMUSIC_ACTION_DELAY_SECONDS=2.0
```

Playlist dibuat dengan visibilitas `PRIVATE`. Tidak ada perubahan pada akun sampai user meninjau nama rekomendasi atau mengisi nama custom, lalu mencentang persetujuan pada halaman review.

## Proteksi Online dan Anti-Abuse

Aplikasi memiliki proteksi level Flask:

- rate limit global untuk seluruh request;
- limit khusus untuk login, register, connect akun, OAuth, analyze Gemini, publish, dan aksi kelola playlist;
- CSRF token untuk form, termasuk login dan register;
- batas ukuran request supaya form/cookie/link tidak bisa dikirim terlalu besar;
- session cookie `HttpOnly`, `SameSite=Lax`, dan `Secure` saat deploy HTTPS;
- security headers seperti CSP, X-Frame-Options, Referrer-Policy, dan Permissions-Policy;
- auto logout setelah idle sesuai `SESSION_IDLE_TIMEOUT_SECONDS`.

Konfigurasi `.env`:

```dotenv
RATE_LIMIT_ENABLED=1
RATE_LIMIT_STORAGE_URI=memory://
RATE_LIMIT_DEFAULTS=180 per minute,1800 per hour
SECURITY_HEADERS_ENABLED=1
TRUST_PROXY_HEADERS=1
SESSION_COOKIE_SECURE=1
SESSION_COOKIE_SAMESITE=Lax
MAX_CONTENT_LENGTH=262144
SECURITY_HSTS_ENABLED=1
```

Untuk deploy serverless seperti Vercel, jangan mengandalkan `memory://` sebagai proteksi utama karena setiap instance dapat memiliki memori sendiri. Pakai Redis/Upstash untuk rate limit yang konsisten:

```dotenv
RATE_LIMIT_STORAGE_URI=redis://default:password@host:port
```

DDoS besar tetap harus ditahan di edge. Saat deploy di Vercel, aktifkan dan pantau **Vercel Firewall/WAF** dari dashboard project. Jika sedang diserang, gunakan Attack Challenge Mode atau block IP/ASN/country yang terlihat dari Firewall logs.

## Pengujian

```powershell
.\.venv\Scripts\python -m pytest
```

Catatan: `ytmusicapi` adalah API tidak resmi. Perubahan perilaku YouTube Music dapat memerlukan penyesuaian aplikasi di kemudian hari.
