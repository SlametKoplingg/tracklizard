# tracklizard — TEST REPORT (2 Des 2026, ~20:20 WIB)

## Ringkasan

- `python3 test_local.py --mock` — **0 gagal** (41 cek).
- `python3 test_local.py --live` — **0 gagal** (41 cek).
- `getMe` — ok:true, @tracklizard_bot, id 9233490948.
- `getWebhookInfo` — ok:true, belum ada webhook (`url: ""`, 0 pending).
- Tidak ada secret di file/log (grep bersih, lihat bawah).

## Perintah (final — semua jalan)

| Perintah | Status | Catatan |
|---|---|---|
| /start | ✅ jalan | Sambutan + cara pakai, ikut bahasa pilihan |
| /help | ✅ jalan | Panduan + daftar perintah |
| /check | ✅ jalan | Cek satu klaim; tanpa argumen -> usage; dukung /check@tracklizard_bot |
| /search | ✅ jalan | Cari arsip feed (snapshot v6, 12 vonis); tanpa hasil -> jujur kosong |
| /feed | ✅ jalan | Ringkasan + 12 vonis + waktu cek (WIB) + mode API |
| /lang | ✅ jalan | en/id/zh/ja + invalid + tanpa argumen; balasan ikut bahasa |
| /profile | ✅ jalan | XP, level, total cek, streak, badge, badge berikutnya |
| /claim | ❌ sengaja TIDAK dibuat | Dicoret user 20:14 WIB; bot mengarahkan ke /check |
| pesan biasa | ✅ jalan | Dicek langsung seperti /check |

## Verifikasi klaim (engine, dipakai ulang verbatim)

Mock (fixture: BTC $92.000, SOL $145):
- "Harga Bitcoin di atas $50.000" -> BENAR
- "Harga Solana di bawah $1" -> SALAH
- "Bitcoin price is $100,000" -> MENYESATKAN (selisih 8%, dalam band
  engine 5%/15%)
- "Bitcoin akan mencapai $200.000 bulan depan" ->
  TIDAK_DAPAT_DIVERIFIKASI

Live (CoinGecko, 2 Des ~20:20 WIB, BTC ~$59.8rb, SOL ~$72):
- "Harga Bitcoin di atas $50.000" -> BENAR
- "Harga Solana di bawah $1" -> SALAH
- "Bitcoin price is $100,000" -> SALAH
- "Bitcoin akan mencapai $200.000 bulan depan" ->
  TIDAK_DAPAT_DIVERIFIKASI

Catatan mode: dari VM, endpoint pro-api CoinGecko jawab 401/403
(kemungkinan IP egress VM diblokir) sehingga engine fallback ke mode
demo — tapi tetap dapat data live dan vonis benar. Mode pro sudah
terverifikasi di Kaggle v6; dari Vercel (IP egress lain) mode pro
diharapkan jalan.

## XP / level / badge (semua dites mock + live)

- +10 XP per cek berhasil (/check dan pesan biasa). /feed, /search,
  /lang, /profile tidak memberi XP (dites).
- Level = floor(XP/100) + 1. 10 cek -> 100 XP -> Level 2 (dites).
- Badge terbuka otomatis + diumumkan di balasan cek:
  Cek Pertama (1), Pemburu Klaim (10), Detektif Klaim (50),
  Master Verifikator (100), Streak 3 Hari, Streak 7 Hari.
  Dites: badge pertama muncul di cek ke-1, Pemburu Klaim di cek
  ke-10. Badge 50/100 dan streak 7 belum dites end-to-end (butuh
  50/100 cek / 7 hari) — logikanya sama, ambang di `BADGES`.
- Streak: 2x cek di hari yang sama -> streak tetap 1; cek hari
  berikut (simulasi tanggal kemarin) -> streak 2 (dites).
- /profile kosong -> ajakan cek + catatan penyimpanan sementara.

## Kartu vonis shareable

- Balasan hasil cek berisi tombol inline "Bagikan ke X" (atau
  "Share on X" / "分享到 X" / "X で共有" sesuai bahasa) yang membuka
  X intent tweet dengan ringkasan vonis + klaim + harga live +
  "via tracklizard". URL tombol dites (awalan
  `https://twitter.com/intent/tweet?text=` benar).
- Pesan balasan sendiri adalah kartu terformat (vonis + klaim +
  bukti + "Data by CoinGecko API").
- Kartu gambar (PIL) TIDAK dibuat: butuh hosting gambar (Blob)
  yang saat ini terblokir; pesan terformat + tombol share adalah
  implementasi yang bisa jalan end-to-end (sesuai pilihan yang
  diizinkan tugas).

## Bahasa (4 bahasa)

- Chrome UI (sambutan, bantuan, label, /feed, /search, /profile,
  pesan error) diterjemahkan ke EN/ID/ZH/JA (dites semua).
- Penjelasan vonis dari engine (ID + EN saja di v1); untuk ZH/JA
  tampil penjelasan EN + catatan "hanya tersedia dalam bahasa
  Inggris" (dites).
- Preferensi /lang disimpan di state user (dan cache memori);
  tanpa pilihan, balasan ikut bahasa klaim, default Indonesia.

## Penyimpanan state

- `MemoryStore` aktif saat ini (tidak ada `BLOB_READ_WRITE_TOKEN`):
  semua tes di atas jalan di memori proses.
- `BlobStore` (Vercel Blob, satu JSON private per user) sudah
  ditulis tapi BELUM terverifikasi live — store belum dibuat
  (terblokir Vercel 403, lihat README).
- `/profile` menampilkan catatan jujur saat penyimpanan belum
  persisten.

## Bukan dites / belum bisa dites

- Tes live kirim pesan ke bot butuh user (chat dari HP) — belum
  jalan karena webhook belum hidup (deploy terblokir).
- `setWebhook` belum dijalankan (menunggu URL Vercel hidup).
- `sendMessage`/`getUpdates` helper belum dites ke chat nyata.
- Deploy Vercel + env var + Blob store: terblokir 403 team scope.

## Kebocoran secret

- `grep CG-` di `bot/`: hanya komentar kode ("Key format CG-..."),
  bukan nilai key.
- `grep hsurr` / pola token: nihil.
- File kredensial (`~/.coingecko/credentials`, mode 600) tidak
  disalin ke proyek. Key live hanya dibaca di dalam proses tes
  (panjangnya saja yang di-print, bukan nilainya).
