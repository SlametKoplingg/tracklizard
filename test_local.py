#!/usr/bin/env python3
"""Tes lokal webhook tracklizard (tanpa deploy).

  python3 test_local.py --mock    # engine mock (fixture), tanpa jaringan
  python3 test_local.py --live    # engine live CoinGecko, key dibaca dari
                                  # ~/.coingecko/credentials DI DALAM proses,
                                  # tidak pernah di-print.

Menguji: /start, /help, /check, /search, /feed, /lang (en/id/zh/ja),
/claim (redirect ke /check), /profile, XP (+10/cek), level (100 XP),
badge (1/10/50/100 cek, streak 3/7 hari), tombol share ke X,
perintah tak dikenal, pesan biasa, pesan tanpa teks, update kosong,
gating grup.
Keluar 0 kalau semua lolos.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "api"))
import webhook

CASES_MOCK = [
    ("Harga Bitcoin di atas $50.000", "BENAR"),
    ("Harga Solana di bawah $1", "SALAH"),
    # Mock BTC $92.000 vs klaim $100.000: selisih 8% -> dalam band
    # MENYESATKAN engine (5% ketat / 15% lebar).
    ("Bitcoin price is $100,000", "MENYESATKAN"),
    ("Bitcoin akan mencapai $200.000 bulan depan",
     "TIDAK_DAPAT_DIVERIFIKASI"),
]

CASES_LIVE = [
    # Ekspektasi terhadap data live saat tes (2 Des 2026, BTC ~$59rb,
    # SOL ~$72). Kalau harga bergerak jauh, sesuaikan.
    ("Harga Bitcoin di atas $50.000", "BENAR"),
    ("Harga Solana di bawah $1", "SALAH"),
    ("Bitcoin price is $100,000", "SALAH"),
    ("Bitcoin akan mencapai $200.000 bulan depan",
     "TIDAK_DAPAT_DIVERIFIKASI"),
]


def upd(text, chat_id=1, chat_type="private", entities=None):
    msg = {"chat": {"id": chat_id, "type": chat_type}}
    if text is not None:
        msg["text"] = text
    if entities:
        msg["entities"] = entities
    return {"message": msg}


def run(mock):
    fails = 0

    def check(name, cond, extra=""):
        nonlocal fails
        print(("PASS " if cond else "FAIL ") + name
              + (" :: " + extra if extra else ""))
        if not cond:
            fails += 1

    # /start dan /help (default bahasa en)
    r = webhook.handle_update(upd("/start"), mock=mock)
    check("/start balas welcome (id)", r and "tracklizard" in r["text"]
          and r["method"] == "sendMessage")
    r = webhook.handle_update(upd("/help"), mock=mock)
    check("/help balas panduan", r and "how to use" in r["text"]
          and "/check" in r["text"] and "/search" in r["text"]
          and "/feed" in r["text"] and "/lang" in r["text"])

    # Pesan tanpa teks / update kosong
    r = webhook.handle_update(upd(None), mock=mock)
    check("pesan tanpa teks dibalas sopan", r and "send the claim as text" in r["text"])
    check("update kosong -> None", webhook.handle_update({}, mock=mock) is None)

    # Perintah tak dikenal -> help
    r = webhook.handle_update(upd("/ngawur"), mock=mock)
    check("perintah tak dikenal -> help", r and "how to use" in r["text"])

    # /claim TIDAK dipakai -> redirect ke /check
    r = webhook.handle_update(upd("/claim Solana is below $1"), mock=mock)
    check("/claim redirect ke /check (tidak dicek)",
          r and "/check" in r["text"] and "/claim is not used" in r["text"])

    # /check tanpa argumen -> usage
    r = webhook.handle_update(upd("/check"), mock=mock)
    check("/check tanpa argumen -> usage", r and "/check" in r["text"]
          and "Solana" in r["text"])

    # /check + /check@tracklizard_bot + pesan biasa
    cases = CASES_MOCK if mock else CASES_LIVE
    for text, expected in cases:
        res = webhook.verify_claim(text, mock=mock)
        got = res["verdict"]
        check("klaim %r -> %s" % (text[:40], got), got == expected,
              "harap %s, mode=%s" % (expected, res["api_mode"]))
        for cmd_text in ("/check " + text, text):
            r = webhook.handle_update(upd(cmd_text), mock=mock)
            rlang = "en"  # chat 1 tanpa preferensi -> default EN
            disp = webhook.VERDICT_I18N[got][rlang]
            check("  %s dibalas vonis + kredit"
                  % ("cmd" if cmd_text.startswith("/") else "teks"),
                  r and disp in r["text"] and "CoinGecko" in r["text"]
                  and r["chat_id"] == 1 and len(r["text"]) <= 4096)
        r = webhook.handle_update(upd("/check@tracklizard_bot " + text),
                                  mock=mock)
        rlang = "en"
        check("  /check@tracklizard_bot jalan",
              r and webhook.VERDICT_I18N[got][rlang] in r["text"])

    # /search
    r = webhook.handle_update(upd("/search"), mock=mock)
    check("/search tanpa argumen -> usage", r and "/search" in r["text"])
    r = webhook.handle_update(upd("/search Solana"), mock=mock)
    check("/search Solana ketemu vonis Solana",
          r and "Solana" in r["text"] and "CoinGecko" in r["text"])
    r = webhook.handle_update(upd("/search dogecoin"), mock=mock)
    check("/search dogecoin -> jujur kosong",
          r and "No saved verified claims found" in r["text"])
    r = webhook.handle_update(upd("/search bitcoin"), mock=mock)
    check("/search bitcoin ketemu", r and "Bitcoin" in r["text"])

    # /feed
    r = webhook.handle_update(upd("/feed"), mock=mock)
    check("/feed tampil ringkasan + 12 vonis",
          r and "Latest verified claims" in r["text"]
          and "Checked" in r["text"] and "CoinGecko" in r["text"]
          and len(r["text"]) <= 4096)

    # /lang
    r = webhook.handle_update(upd("/lang"), mock=mock)
    check("/lang tanpa argumen -> prompt 4 bahasa",
          r and "/lang en" in r["text"] and "日本語" in r["text"])
    r = webhook.handle_update(upd("/lang xx"), mock=mock)
    check("/lang xx -> invalid", r and "Unknown language code" in r["text"])
    for code, marker in (("en", "Reply language set to English"),
                         ("zh", "回复语言已设为中文"),
                         ("ja", "返信言語を日本語に設定しました"),
                         ("id", "Bahasa balasan diatur")):
        r = webhook.handle_update(upd("/lang " + code, chat_id=900 + len(code)),
                                  mock=mock)
        check("/lang %s -> konfirmasi bahasa itu" % code,
              r and marker in r["text"])
    # Sesudah /lang en, /help berikutnya balas bahasa Inggris
    webhook.handle_update(upd("/lang en", chat_id=777), mock=mock)
    r = webhook.handle_update(upd("/help", chat_id=777), mock=mock)
    check("/lang en lalu /help berbahasa Inggris",
          r and "how to use" in r["text"])
    r = webhook.handle_update(upd("/feed", chat_id=777), mock=mock)
    check("/lang en lalu /feed berbahasa Inggris",
          r and "Latest verified claims" in r["text"])
    # /lang zh lalu /check: chrome ZH, penjelasan EN + catatan
    webhook.handle_update(upd("/lang zh", chat_id=778), mock=mock)
    r = webhook.handle_update(upd("/check Harga Solana di bawah $1",
                                  chat_id=778), mock=mock)
    check("/lang zh lalu /check chrome ZH + catatan EN",
          r and "结论" in r["text"] and "仅提供英文版本" in r["text"])

    # /profile kosong + XP + badge + share
    r = webhook.handle_update(upd("/profile", chat_id=700), mock=mock)
    check("/profile kosong -> ajakan cek + catatan sementara",
          r and "don't have XP yet" in r["text"]
          and "not persistent yet" in r["text"])
    r = webhook.handle_update(upd("/check Harga Solana di bawah $1",
                                  chat_id=701), mock=mock)
    check("cek pertama -> +10 XP + badge First Check + tombol share",
          r and "+10 XP" in r["text"] and "New badge unlocked" in r["text"]
          and "First Check" in r["text"]
          and r.get("reply_markup", {}).get("inline_keyboard", [[{}]])[0][0]
          .get("url", "").startswith("https://twitter.com/intent/tweet?text=")
          and r["reply_markup"]["inline_keyboard"][0][0]["text"]
          == "Share on X")
    r = webhook.handle_update(upd("/profile", chat_id=701), mock=mock)
    check("/profile sesudah 1 cek: Level 1, 10 XP, streak 1",
          r and "Level 1" in r["text"] and "10 XP" in r["text"]
          and "Total checks: 1" in r["text"] and "Daily streak: 1 days"
          in r["text"] and "First Check" in r["text"])
    # 10 cek -> Level 2 (100 XP) + badge Pemburu Klaim
    for _ in range(10):
        webhook.handle_update(upd("Harga Solana di bawah $1", chat_id=702),
                              mock=mock)
    r = webhook.handle_update(upd("/profile", chat_id=702), mock=mock)
    check("10 cek -> Level 2, 100 XP, badge Claim Hunter",
          r and "Level 2" in r["text"] and "100 XP" in r["text"]
          and "Claim Hunter" in r["text"])
    # Streak: 2x cek hari yang sama -> streak tetap 1; lalu simulasikan
    # kemarin dan cek lagi -> streak 2
    webhook.handle_update(upd("Harga Solana di bawah $1", chat_id=703),
                          mock=mock)
    webhook.handle_update(upd("Harga Solana di bawah $1", chat_id=703),
                          mock=mock)
    st = webhook.load_state(703)
    check("2x cek hari sama -> streak 1",
          st["streak"] == 1 and st["checks"] == 2)
    import datetime as _dt
    st["last_check"] = (_dt.date.today()
                        - _dt.timedelta(days=1)).isoformat()
    webhook.STORE.save_user(703, st)
    webhook.handle_update(upd("Harga Solana di bawah $1", chat_id=703),
                          mock=mock)
    st = webhook.load_state(703)
    check("cek hari berikut -> streak 2", st["streak"] == 2)
    # /feed, /search, /lang, /profile TIDAK memberi XP
    webhook.handle_update(upd("Harga Solana di bawah $1", chat_id=704),
                          mock=mock)
    webhook.handle_update(upd("/feed", chat_id=704), mock=mock)
    webhook.handle_update(upd("/search Solana", chat_id=704), mock=mock)
    webhook.handle_update(upd("/lang en", chat_id=704), mock=mock)
    r = webhook.handle_update(upd("/profile", chat_id=704), mock=mock)
    check("feed/search/lang/profile tidak tambah XP (tetap 10 XP, 1 cek)",
          r and "10 XP" in r["text"] and "Total checks: 1" in r["text"])
    # /profile ikut bahasa pilihan (EN)
    check("/profile EN sesudah /lang en",
          r and "Level 1" in r["text"] and "Daily streak" in r["text"])

    # Gating grup: teks biasa di grup tanpa mention -> None
    r = webhook.handle_update(
        upd("Harga Solana di bawah $1", chat_id=5, chat_type="group"),
        mock=mock)
    check("grup tanpa mention -> None (tidak spam)", r is None)
    r = webhook.handle_update(
        upd("/check Harga Solana di bawah $1", chat_id=5,
            chat_type="group"), mock=mock)
    check("grup perintah /check tetap jalan",
          r and r["chat_id"] == 5 and "FALSE" in r["text"])

    print("---")
    print("mock=%s, gagal: %d" % (mock, fails))
    return 1 if fails else 0


if __name__ == "__main__":
    mock = "--live" not in sys.argv
    if not mock:
        # Baca key dari file mode 600, set env di dalam proses saja.
        # Nilai key tidak pernah di-print.
        with open(os.path.expanduser("~/.coingecko/credentials"),
                  encoding="utf-8") as f:
            key = f.read().strip()
        os.environ["COINGECKO_API_KEY"] = key
        print("key live terbaca dari file (panjang %d karakter, "
              "nilai tidak ditampilkan)" % len(key))
    raise SystemExit(run(mock))
