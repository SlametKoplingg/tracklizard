# Aset visual — menunggu kiriman user (2 Des 2026 ~20:32 WIB)

User (kakangku) mau bikin sendiri:
- Logo lizard (tokek) tracklizard
- Gambar kartu vonis (desain kartu shareable)

JANGAN generate logo/placeholder sendiri. Saat aset datang:
- Logo: minta PNG transparan, pakai di kartu gambar + sambutan bot.
- Gambar kartu: pakai sebagai template/desain kartu vonis; bot tetap mengisi vonis + klaim + harga live + confidence di atasnya.
- Sampai aset datang, kartu tetap versi pesan terformat + tombol "Bagikan ke X".
- **UPDATE 21:10 WIB: user kirim logo (file 1632x1632) tapi gambarnya PUTIH POLOS semua — tidak kelihatan apa-apa. Kemungkinan logonya putih/terang di atas transparan, lalu WhatsApp mengubah transparannya jadi putih. Minta kirim ulang sebagai FILE/DOKUMEN (bukan foto) atau di atas background gelap.**
- **UPDATE 21:11 WIB: LOGO DITERIMA — user kirim ulang PNG 3264x3264 RGBA (transparan, putih): tokek + kaca pembesar dari pola tulisan kecil. Disimpan di bot/assets/logo.png. Preview kartu pakai logo user: bot/assets/card-preview.png (1080x1450, digambar PIL dari logo asli).**
- **DESAIN KARTU (contoh user, 21:24 WIB): background wallpaper Bliss (bukit hijau + langit biru, file bot/assets/card-background.jpg); logo putih pojok kiri atas; kiri = kata vonis gede (FAKE) + klaim; KANAN = panel KLARIFIKASI (harga live, perubahan 24 jam, sumber CoinGecko, kepercayaan + bar, footer "Data by CoinGecko API"). Generator: bot/assets/make_card.py; preview terbaru: bot/assets/card-preview.png (1632x1125, panel kanan sudah diisi SOL live $72.28). Contoh asli user: bot/assets/card-example-user.jpg. Catatan: gambar pertama (cuma background) salah kirim user 21:24, yang benar gambar kedua.**

## Desain kartu vonis (spesifikasi user)

Contoh referensi desain (dibuat Slamet 20:31 WIB, sudah ditunjukkan ke user):
~/workspace/imagine_media/media-generation-tracklizard-verdict-card-previ-0-8051898c-7c65-4667-954a-8f1eee7dc216.webp
