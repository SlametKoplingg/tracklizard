# tracklizard — Telegram bot (CoinGecko Long Tail claim verifier)

Bot Telegram untuk agen verifikator klaim kripto. User kirim klaim ke
[@tracklizard_bot](https://t.me/tracklizard_bot), bot membalas vonis
BENAR / SALAH / MENYESATKAN / TIDAK_DAPAT_DIVERIFIKASI + skor
kepercayaan + penjelasan (ID + EN) + bukti dari data live CoinGecko.

## Perintah (final, user 2 Des 20:14 + 20:16 WIB — TANPA /claim)

```
start   - Start tracklizard
help    - How to use this bot
check   - Check a claim, e.g. /check Solana is below $1
search  - Search verified claims, e.g. /search Solana
feed    - Latest verified claims
lang    - Choose language (EN/ID/ZH/JA)
profile - See your XP, level, and badges
```

Pesan teks biasa juga dicek langsung. `/claim` sengaja TIDAK
diimplementasikan (dicoret user); kalau dikirim, bot mengarahkan ke
`/check`. Bahasa balasan mengikuti pilihan `/lang`; kalau belum
dipilih, ikut bahasa klaim (default Indonesia). Penjelasan vonis
berasal dari engine (ID + EN di v1); untuk ZH/JA tampil penjelasan
EN + catatan.

## Gamifikasi

- **XP**: +10 XP tiap cek berhasil (lewat `/check` atau pesan biasa).
  `/feed`, `/search`, `/lang`, `/profile` tidak memberi XP.
- **Level**: naik tiap 100 XP — Level 1 dari 0 XP, Level 2 dari 100
  XP, dst (level = floor(XP/100) + 1).
- **Badge** (otomatis dari aktivitas, tampil di `/profile`):
  - 🐣 Cek Pertama — 1 cek
  - 🔍 Pemburu Klaim — 10 cek
  - 🕵️ Detektif Klaim — 50 cek
  - 👑 Master Verifikator — 100 cek
  - 🔥 Streak 3 Hari — cek 3 hari berurutan
  - 🔥🔥 Streak 7 Hari — cek 7 hari berurutan
  Streak dihitung dari tanggal UTC; cek 2x di hari yang sama tidak
  menambah streak, sehari bolong mereset ke 1.
- **Kartu vonis shareable**: tiap balasan hasil cek berisi tombol
  inline "Bagikan ke X" yang membuka X intent tweet dengan ringkasan
  vonis (vonis + klaim + harga live + kredit). Pesan balasan sendiri
  adalah kartu terformat (vonis + klaim + bukti + "Data by CoinGecko
  API"). Kartu gambar (PIL) belum dibuat — butuh hosting gambar
  (Blob) yang saat ini terblokir juga; jadi upgrade nanti.

## Struktur

```
api/
  webhook.py                 # handler Vercel (BaseHTTPRequestHandler)
  claim_verifier_kernel.py   # engine, salinan verbatim dari kernel/
  feed.json                  # snapshot feed v6 (12 vonis) buat /feed & /search
vercel.json                  # maxDuration 60 dtk untuk webhook
test_local.py                # tes lokal (mock + live)
TEST-REPORT.md               # hasil tes
```

## Cara kerja webhook

- Telegram POST update ke `https://tracklizard.vercel.app/api/webhook`.
- Handler menjalankan engine (`verify_claim`) lalu membalas dengan
  cara membalas HTTP POST itu dengan JSON
  `{"method": "sendMessage", "chat_id": ..., "text": ...}` — cara
  resmi Telegram Bot API untuk webhook. Satu balasan = satu method
  call; tombol share dikirim sebagai `reply_markup` di balasan itu.
- **Fungsi ini tidak pernah memegang token bot.** Tidak ada token di
  env var Vercel. Token hanya dipakai dari VM untuk `setWebhook`
  (lewat konektor `custom.telegram-bot-tracklizard`).

## Penyimpanan state (XP/badge/lang)

Fungsi serverless itu stateless, jadi state per user disimpan di luar:

- **Vercel Blob** (dipakai kalau env var `BLOB_READ_WRITE_TOKEN` +
  `BLOB_STORE_BASE` diset): satu JSON private per user di
  `tracklizard/users/<chat_id>.json`. Kode backend sudah ditulis di
  `api/webhook.py` (`BlobStore`) tapi **BELUM terverifikasi live**
  (store belum dibuat — lihat blocker di bawah).
- **MemoryStore** (fallback kalau token Blob tidak diset): state hanya
  di memori instance. XP bisa hilang kalau instance didaur ulang —
  `/profile` menampilkan catatan itu dengan jujur.

## Deploy

1. Buat project Vercel bernama `tracklizard` dari folder ini.
2. Pasang env var `COINGECKO_API_KEY` (type **sensitive**, target
   **production**) dengan Analyst key CoinGecko. Key bocor =
   diskualifikasi hackathon. Nilai key tidak ada di repo ini.
3. Buat Vercel Blob store, pasang env var `BLOB_READ_WRITE_TOKEN` +
   `BLOB_STORE_BASE` (type **sensitive**, target **production**)
   supaya XP/badge/lang persisten.
4. Deploy. URL webhook: `https://tracklizard.vercel.app/api/webhook`.
5. Dari VM, pasang webhook Telegram:

```bash
python3 ~/workspace/custom-connectors/custom.telegram-bot-tracklizard/bin/telegram.py setwebhook --url https://tracklizard.vercel.app/api/webhook
python3 ~/workspace/custom-connectors/custom.telegram-bot-tracklizard/bin/telegram.py getwebhookinfo
```

6. Cek health: buka `https://tracklizard.vercel.app/api/webhook`
   (GET) — harus jawab `{"ok": true, "bot": "tracklizard"}`.

## Tes

Lokal (mock, tanpa jaringan) dan live (pakai key dari
`~/.coingecko/credentials` — dibaca di dalam proses, tidak pernah
di-print):

```bash
python3 test_local.py --mock
python3 test_local.py --live
```

Tes live ke bot: chat [@tracklizard_bot](https://t.me/tracklizard_bot),
kirim misal `Harga Solana di bawah $1` — harus dibalas vonis SALAH
dengan harga live SOL + tombol share + "+10 XP".

## Status deploy (2 Des 2026)

- Webhook selesai ditulis + dites lokal (mock dan live lolos 0 gagal,
  lihat `TEST-REPORT.md`): 7 perintah jalan, XP/badge/streak,
  tombol share, 4 bahasa.
- **BLOCKER: deploy Vercel belum bisa.** Konektor Vercel jawab 403
  team scope `dendriyanto666-1822` (teamId
  `team_M6WORplUY2D4PoGEeSdtIeo5`) saat `list_projects`; tool
  `authorize_team_access` tidak ada di daftar tool konektor, dan
  tidak ada Vercel CLI mandiri di VM (yang ada hanya wrapper MCP).
  Yang dibutuhkan: user menyetujui akses tim Vercel (atau deploy dari
  akun yang scope-nya sudah aktif), lalu langkah deploy 1–6 di atas
  bisa jalan. Pembuatan Blob store (langkah 3) ikut terblokir hal
  yang sama + butuh persetujuan user karena itu layanan baru.
- `setWebhook` dan `getWebhookInfo` sudah ditambahkan ke helper
  tracklizard; `getWebhookInfo` terverifikasi (belum ada webhook,
  `url: ""`, 0 pending update). `setWebhook` menunggu URL Vercel
  hidup — sengaja belum dipasang ke URL yang belum ada.
- Perintah di BotFather SUDAH dipasang user (7 perintah, "Success!
  Command list updated" 20:19 WIB) — tinggal webhook-nya hidup.
