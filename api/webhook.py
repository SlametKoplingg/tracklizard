"""tracklizard — Telegram webhook (Vercel Python serverless).

User kirim klaim ke bot @tracklizard_bot, webhook ini mengeceknya dengan
engine Long Tail Claim Verifier lalu membalas vonis.

PENTING: fungsi ini TIDAK PERNAH memegang token bot. Balasan dikirim
dengan cara membalas HTTP POST webhook Telegram dengan JSON
{"method": "sendMessage", "chat_id": ..., "text": ...} — cara resmi
Telegram Bot API untuk webhook. Jadi tidak ada token di env var Vercel.

CoinGecko Analyst key dibaca engine dari env var COINGECKO_API_KEY
(pasang sebagai env var SENSITIVE di Vercel, target production).
Nilai key TIDAK PERNAH di-print / masuk log.

Perintah (final, user 2 Des 20:14 WIB — /claim TIDAK dipakai):
  /start, /help, /check <klaim>, /search <kata kunci>, /feed, /lang <kode>,
  /profile
Pesan teks biasa juga dicek langsung. Bahasa balasan: EN/ID/ZH/JA
(pilihan per chat via /lang; kalau belum dipilih, default Inggris —
keputusan user 2 Des ~21:48 WIB).

Gamifikasi (user 2 Des 20:16 WIB): tiap cek berhasil +10 XP, naik level
tiap 100 XP, badge otomatis (cek pertama, 10/50/100 cek, streak 3/7
hari), /profile buat lihat semuanya. Hasil /check bisa dibagikan ke X
lewat tombol share di balasan.
"""

import html
import importlib.util
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import claim_verifier_kernel as engine

BOT_NAME = "tracklizard"
BOT_USERNAME = "tracklizard_bot"
CREDIT = "Data by CoinGecko API"

# ------------------------------------------------------------------ i18n
# Chrome UI dalam 4 bahasa. Penjelasan vonis berasal dari engine
# (ID + EN saja di v1); untuk ZH/JA tampil penjelasan EN + catatan.
T = {
    "id": {
        "welcome": (
            "Halo, saya <b>tracklizard</b> — bot pemeriksa klaim kripto.\n"
            "Tempel klaim atau post X apa pun, saya cek ke data live "
            "CoinGecko dan kasih vonis: BENAR / SALAH / MENYESATKAN / "
            "TIDAK_DAPAT_DIVERIFIKASI.\n\n"
            "Contoh:\n"
            "<code>Harga Solana di bawah $1</code>\n"
            "<code>Bitcoin price is $100,000</code>\n\n"
            "Perintah: /check, /search, /feed, /lang, /profile — ketik "
            "/help untuk panduan."),
        "help": (
            "<b>tracklizard — cara pakai</b>\n\n"
            "• Kirim klaim apa pun sebagai teks, atau pakai "
            "<code>/check &lt;klaim&gt;</code>\n"
            "• <code>/search &lt;kata kunci&gt;</code> — cari di arsip "
            "klaim yang sudah terverifikasi, misal /search Solana\n"
            "• <code>/feed</code> — klaim terverifikasi terbaru\n"
            "• <code>/lang &lt;en|id|zh|ja&gt;</code> — pilih bahasa "
            "balasan\n"
            "• <code>/profile</code> — lihat XP, level, dan badge\n\n"
            "Yang bisa dicek v1: harga (ambang / sama dengan), market "
            "cap, perubahan % 24 jam, arah harga, peringkat market cap "
            "— untuk Bitcoin, Solana, AAPLx, TSLAx. Prediksi dan opini "
            "tidak bisa dicek dari data pasar.\n\n" + CREDIT),
        "result_title": "tracklizard — hasil cek klaim",
        "claim": "Klaim",
        "verdict": "Vonis",
        "confidence": "kepercayaan",
        "evidence": "Bukti",
        "no_text": "Kirim klaimnya sebagai teks ya, misal: "
                   "<code>Harga Solana di bawah $1</code>",
        "check_usage": "Tulis klaimnya setelah /check, contoh:\n"
                       "<code>/check Solana is below $1</code>",
        "search_usage": "Tulis kata kuncinya setelah /search, contoh:\n"
                        "<code>/search Solana</code>",
        "search_empty": "Belum ada klaim tersimpan untuk “%s”.",
        "search_title": "Hasil pencarian “%s”",
        "feed_title": "Klaim terverifikasi terbaru",
        "feed_checked": "Dicek %s (mode %s)",
        "feed_empty": "Feed masih kosong.",
        "lang_prompt": "Pilih bahasa balasan:\n"
                       "<code>/lang en</code> — English\n"
                       "<code>/lang id</code> — Bahasa Indonesia\n"
                       "<code>/lang zh</code> — 中文\n"
                       "<code>/lang ja</code> — 日本語",
        "lang_set": "Bahasa balasan diatur ke Bahasa Indonesia.",
        "lang_invalid": "Kode bahasa tidak dikenal. Pakai en, id, zh, "
                        "atau ja — contoh: /lang en",
        "claim_redirect": "/claim tidak dipakai — pakai /check ya, "
                          "contoh: <code>/check Solana is below $1</code>",
        "error": "Maaf, pengecekan gagal — data CoinGecko tidak bisa "
                 "dijangkau saat ini. Coba lagi sebentar lagi.",
        "expl_note": "",
    },
    "en": {
        "welcome": (
            "Hi, I'm <b>tracklizard</b> — a crypto claim checker bot.\n"
            "Paste any claim or X post and I'll check it against live "
            "CoinGecko data with a verdict: TRUE / FALSE / MISLEADING / "
            "UNVERIFIABLE.\n\n"
            "Examples:\n"
            "<code>Solana is below $1</code>\n"
            "<code>Bitcoin price is $100,000</code>\n\n"
            "Commands: /check, /search, /feed, /lang, /profile — type "
            "/help for the guide."),
        "help": (
            "<b>tracklizard — how to use</b>\n\n"
            "• Send any claim as text, or use "
            "<code>/check &lt;claim&gt;</code>\n"
            "• <code>/search &lt;keyword&gt;</code> — search the "
            "archive of verified claims, e.g. /search Solana\n"
            "• <code>/feed</code> — latest verified claims\n"
            "• <code>/lang &lt;en|id|zh|ja&gt;</code> — choose reply "
            "language\n"
            "• <code>/profile</code> — see your XP, level, and badges\n\n"
            "What v1 can check: price (threshold / equals), market cap, "
            "24h % change, price direction, market cap rank — for "
            "Bitcoin, Solana, AAPLx, TSLAx. Predictions and opinions "
            "cannot be checked against market data.\n\n" + CREDIT),
        "result_title": "tracklizard — claim check result",
        "claim": "Claim",
        "verdict": "Verdict",
        "confidence": "confidence",
        "evidence": "Evidence",
        "no_text": "Please send the claim as text, e.g. "
                   "<code>Solana is below $1</code>",
        "check_usage": "Write the claim after /check, e.g.:\n"
                       "<code>/check Solana is below $1</code>",
        "search_usage": "Write the keyword after /search, e.g.:\n"
                        "<code>/search Solana</code>",
        "search_empty": "No saved verified claims found for “%s” yet.",
        "search_title": "Search results for “%s”",
        "feed_title": "Latest verified claims",
        "feed_checked": "Checked %s (mode %s)",
        "feed_empty": "The feed is still empty.",
        "lang_prompt": "Choose reply language:\n"
                       "<code>/lang en</code> — English\n"
                       "<code>/lang id</code> — Bahasa Indonesia\n"
                       "<code>/lang zh</code> — 中文\n"
                       "<code>/lang ja</code> — 日本語",
        "lang_set": "Reply language set to English.",
        "lang_invalid": "Unknown language code. Use en, id, zh, or ja — "
                        "e.g. /lang en",
        "claim_redirect": "/claim is not used — please use /check, e.g. "
                          "<code>/check Solana is below $1</code>",
        "error": "Sorry, the check failed — CoinGecko data is "
                 "unreachable right now. Please try again shortly.",
        "expl_note": "",
    },
    "zh": {
        "welcome": (
            "你好，我是 <b>tracklizard</b>——加密货币声明验证机器人。\n"
            "发送任何声明或 X 帖子，我会根据 CoinGecko 实时数据进行核查，"
            "并给出结论：正确 / 错误 / 误导 / 无法验证。\n\n"
            "例如：\n"
            "<code>Solana 价格低于 $1</code>\n"
            "<code>Bitcoin price is $100,000</code>\n\n"
            "命令：/check、/search、/feed、/lang、/profile——输入 /help "
            "查看帮助。"),
        "help": (
            "<b>tracklizard——使用方法</b>\n\n"
            "• 直接发送声明文本，或使用 "
            "<code>/check &lt;声明&gt;</code>\n"
            "• <code>/search &lt;关键词&gt;</code>——搜索已验证声明档案，"
            "例如 /search Solana\n"
            "• <code>/feed</code>——最新已验证声明\n"
            "• <code>/lang &lt;en|id|zh|ja&gt;</code>——选择回复语言\n"
            "• <code>/profile</code>——查看 XP、等级和徽章\n\n"
            "v1 可核查：价格（阈值/等于）、市值、24 小时涨跌幅、价格方向、"
            "市值排名——支持比特币、Solana、AAPLx、TSLAx。预测和观点无法"
            "用市场数据核查。\n\n" + CREDIT),
        "result_title": "tracklizard——声明核查结果",
        "claim": "声明",
        "verdict": "结论",
        "confidence": "可信度",
        "evidence": "证据",
        "no_text": "请以文本形式发送声明，例如："
                   "<code>Solana 价格低于 $1</code>",
        "check_usage": "请在 /check 后写下声明，例如：\n"
                       "<code>/check Solana is below $1</code>",
        "search_usage": "请在 /search 后写下关键词，例如：\n"
                        "<code>/search Solana</code>",
        "search_empty": "暂未找到与“%s”相关的已验证声明。",
        "search_title": "“%s”的搜索结果",
        "feed_title": "最新已验证声明",
        "feed_checked": "核查于 %s（模式 %s）",
        "feed_empty": "动态目前为空。",
        "lang_prompt": "请选择回复语言：\n"
                       "<code>/lang en</code> — English\n"
                       "<code>/lang id</code> — Bahasa Indonesia\n"
                       "<code>/lang zh</code> — 中文\n"
                       "<code>/lang ja</code> — 日本語",
        "lang_set": "回复语言已设为中文。",
        "lang_invalid": "未知的语言代码。请使用 en、id、zh 或 ja——"
                        "例如：/lang en",
        "claim_redirect": "不使用 /claim，请使用 /check，例如："
                          "<code>/check Solana is below $1</code>",
        "error": "抱歉，核查失败——目前无法获取 CoinGecko 数据。"
                 "请稍后再试。",
        "expl_note": "（详细说明目前仅提供英文版本）",
    },
    "ja": {
        "welcome": (
            "こんにちは、<b>tracklizard</b>です——暗号資産の主張を検証する"
            "ボットです。\n主張や X の投稿を送ってください。CoinGecko の"
            "ライブデータと照合し、判定をお返しします：正しい / 誤り / "
            "誤解を招く / 検証不能。\n\n"
            "例：\n"
            "<code>Solana 価格は $1 未満</code>\n"
            "<code>Bitcoin price is $100,000</code>\n\n"
            "コマンド：/check、/search、/feed、/lang、/profile——/help で"
            "ヘルプを表示します。"),
        "help": (
            "<b>tracklizard——使い方</b>\n\n"
            "• 主張をテキストで送るか、"
            "<code>/check &lt;主張&gt;</code> を使います\n"
            "• <code>/search &lt;キーワード&gt;</code>——検証済み主張の"
            "アーカイブを検索します（例：/search Solana）\n"
            "• <code>/feed</code>——最新の検証済み主張\n"
            "• <code>/lang &lt;en|id|zh|ja&gt;</code>——返信言語を選択\n"
            "• <code>/profile</code>——XP、レベル、バッジを確認\n\n"
            "v1 で検証できるもの：価格（しきい値/一致）、時価総額、24時間"
            "変動率、価格の方向、時価総額ランク——ビットコイン、Solana、"
            "AAPLx、TSLAx に対応。予測や意見は市場データでは検証でき"
            "ません。\n\n" + CREDIT),
        "result_title": "tracklizard——主張の検証結果",
        "claim": "主張",
        "verdict": "判定",
        "confidence": "信頼度",
        "evidence": "証拠",
        "no_text": "主張をテキストで送ってください。例："
                   "<code>Solana 価格は $1 未満</code>",
        "check_usage": "/check の後に主張を書いてください。例：\n"
                       "<code>/check Solana is below $1</code>",
        "search_usage": "/search の後にキーワードを書いてください。例：\n"
                        "<code>/search Solana</code>",
        "search_empty": "「%s」に関する保存済みの検証済み主張はまだ"
                        "ありません。",
        "search_title": "「%s」の検索結果",
        "feed_title": "最新の検証済み主張",
        "feed_checked": "検証日時 %s（モード %s）",
        "feed_empty": "フィードはまだ空です。",
        "lang_prompt": "返信言語を選んでください：\n"
                       "<code>/lang en</code> — English\n"
                       "<code>/lang id</code> — Bahasa Indonesia\n"
                       "<code>/lang zh</code> — 中文\n"
                       "<code>/lang ja</code> — 日本語",
        "lang_set": "返信言語を日本語に設定しました。",
        "lang_invalid": "不明な言語コードです。en、id、zh、ja のいずれ"
                        "かを使ってください（例：/lang en）。",
        "claim_redirect": "/claim は使いません。/check を使ってください。"
                          "例：<code>/check Solana is below $1</code>",
        "error": "申し訳ありません、検証に失敗しました——現在 CoinGecko "
                 "のデータにアクセスできません。しばらくしてからもう一度"
                 "お試しください。",
        "expl_note": "（詳細な説明は現在英語のみです）",
    },
}

# String tambahan: profil / XP / badge / share. Digabung ke T di bawah.
_PROFILE_STRINGS = {
    "id": {
        "xp_note": "Tiap cek dapat +10 XP — naik level tiap 100 XP, "
                   "kumpulkan badge di /profile. Hasil cek bisa "
                   "dibagikan ke X lewat tombol share.",
        "profile_title": "Profil tracklizard",
        "profile_empty": "Kamu belum punya XP — cek klaim pertamamu dulu!",
        "profile_level": "Level %d",
        "profile_xp": "%d XP (%d/%d menuju Level %d)",
        "profile_checks": "Total cek: %d",
        "profile_streak": "Streak harian: %d hari",
        "profile_badges": "Badge (%d)",
        "profile_no_badges": "Belum ada badge.",
        "profile_next": "Badge berikutnya: %s (%s).",
        "next_checks": "%d cek lagi",
        "next_days": "%d hari lagi",
        "profile_temp": "Catatan: penyimpanan XP belum persisten — XP "
                        "bisa hilang kalau server restart.",
        "share_button": "Bagikan ke X",
        "xp_earned": "+%d XP • Level %d (%d/%d)",
        "badge_new": "🎉 Badge baru terbuka: %s %s",
    },
    "en": {
        "xp_note": "Each check earns +10 XP — level up every 100 XP, "
                   "collect badges in /profile. Share results to X "
                   "with the share button.",
        "profile_title": "tracklizard profile",
        "profile_empty": "You don't have XP yet — check your first "
                         "claim!",
        "profile_level": "Level %d",
        "profile_xp": "%d XP (%d/%d to Level %d)",
        "profile_checks": "Total checks: %d",
        "profile_streak": "Daily streak: %d days",
        "profile_badges": "Badges (%d)",
        "profile_no_badges": "No badges yet.",
        "profile_next": "Next badge: %s (%s).",
        "next_checks": "%d more checks",
        "next_days": "%d more days",
        "profile_temp": "Note: XP storage is not persistent yet — XP "
                        "may reset if the server restarts.",
        "share_button": "Share on X",
        "xp_earned": "+%d XP • Level %d (%d/%d)",
        "badge_new": "🎉 New badge unlocked: %s %s",
    },
    "zh": {
        "xp_note": "每次核查可得 +10 XP——每 100 XP 升一级，在 /profile "
                   "查看徽章。核查结果可通过分享按钮分享到 X。",
        "profile_title": "tracklizard 个人资料",
        "profile_empty": "你还没有 XP——先核查你的第一条声明吧！",
        "profile_level": "%d 级",
        "profile_xp": "%d XP（%d/%d，距离 %d 级）",
        "profile_checks": "核查总数：%d",
        "profile_streak": "连续天数：%d 天",
        "profile_badges": "徽章（%d）",
        "profile_no_badges": "暂无徽章。",
        "profile_next": "下一枚徽章：%s（%s）。",
        "next_checks": "还差 %d 次核查",
        "next_days": "还差 %d 天",
        "profile_temp": "注意：XP 存储尚未持久化——服务器重启后 XP "
                        "可能会丢失。",
        "share_button": "分享到 X",
        "xp_earned": "+%d XP • %d 级（%d/%d）",
        "badge_new": "🎉 解锁新徽章：%s %s",
    },
    "ja": {
        "xp_note": "チェックごとに +10 XP——100 XP ごとにレベルアップ。"
                   "バッジは /profile で確認。結果は共有ボタンで X に"
                   "共有できます。",
        "profile_title": "tracklizard プロフィール",
        "profile_empty": "まだ XP がありません——まず主張を検証して"
                         "みましょう！",
        "profile_level": "レベル %d",
        "profile_xp": "%d XP（%d/%d でレベル %d）",
        "profile_checks": "検証回数：%d",
        "profile_streak": "連続日数：%d 日",
        "profile_badges": "バッジ（%d）",
        "profile_no_badges": "バッジはまだありません。",
        "profile_next": "次のバッジ：%s（%s）。",
        "next_checks": "あと %d 回の検証",
        "next_days": "あと %d 日",
        "profile_temp": "注意：XP の保存はまだ永続化されていません——"
                        "サーバー再起動時に XP が失われる場合があります。",
        "share_button": "X で共有",
        "xp_earned": "+%d XP • レベル %d（%d/%d）",
        "badge_new": "🎉 新しいバッジを獲得：%s %s",
    },
}

for _lc, _strings in _PROFILE_STRINGS.items():
    T[_lc].update(_strings)

VERDICT_I18N = {
    "BENAR": {"id": "BENAR", "en": "TRUE", "zh": "正确", "ja": "正しい"},
    "SALAH": {"id": "SALAH", "en": "FALSE", "zh": "错误", "ja": "誤り"},
    "MENYESATKAN": {"id": "MENYESATKAN", "en": "MISLEADING",
                    "zh": "误导", "ja": "誤解を招く"},
    "TIDAK_DAPAT_DIVERIFIKASI": {"id": "TIDAK_DAPAT_DIVERIFIKASI",
                                 "en": "UNVERIFIABLE", "zh": "无法验证",
                                 "ja": "検証不能"},
}

EMOJI = {
    "BENAR": "✅",
    "SALAH": "❌",
    "MENYESATKAN": "⚠️",
    "TIDAK_DAPAT_DIVERIFIKASI": "❓",
}

LANG_NAMES = {"en": "English", "id": "Bahasa Indonesia",
              "zh": "中文", "ja": "日本語"}

# ------------------------------------------------------- penyimpanan state
# XP/badge/lang per user BUTUH penyimpanan persisten karena fungsi
# serverless stateless. Backend aktif dipilih dari env:
#   BLOB_READ_WRITE_TOKEN (+ BLOB_STORE_BASE) set -> Vercel Blob
#   tidak set -> MemoryStore (hanya di memori instance; XP bisa hilang
#   kalau instance didaur ulang — /profile bilang begitu).
# Provisioning store Blob + env var MASIH DIBLOKIR (Vercel 403 team
# scope, lihat bot/README.md). Kode backend Blob sudah ditulis tapi
# BELUM terverifikasi live.

class MemoryStore:
    """State di memori proses. Untuk tes lokal + fallback."""

    persistent = False

    def __init__(self):
        self.data = {}

    def get_user(self, chat_id):
        st = self.data.get(str(chat_id))
        return dict(st) if st else None

    def save_user(self, chat_id, state):
        self.data[str(chat_id)] = dict(state)
        return True


class BlobStore:
    """State di Vercel Blob: satu JSON per user (private).

    PUT https://blob.vercel-storage.com/tracklizard/users/<id>.json
    GET <BLOB_STORE_BASE>/tracklizard/users/<id>.json
    dengan Authorization: Bearer $BLOB_READ_WRITE_TOKEN.
    BELUM terverifikasi live (store belum dibuat — blocker Vercel).
    """

    persistent = True

    def __init__(self, token, store_base=None):
        self.token = token
        self.store_base = (store_base or "").rstrip("/")

    def _headers(self):
        return {"Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
                "x-api-version": "7",
                "x-add-random-suffix": "0"}

    def _key(self, chat_id):
        return "tracklizard/users/%s.json" % chat_id

    def get_user(self, chat_id):
        if not self.store_base:
            return None
        url = "%s/%s" % (self.store_base, self._key(chat_id))
        try:
            req = urllib.request.Request(url, headers=self._headers(),
                                         method="GET")
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def save_user(self, chat_id, state):
        url = "https://blob.vercel-storage.com/%s" % self._key(chat_id)
        data = json.dumps(state).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=data,
                                         headers=self._headers(),
                                         method="PUT")
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
            return True
        except Exception:
            return False

    def put_blob(self, key, data, content_type):
        """PUT byte arbitrer ke Blob (mis. PNG kartu vonis).
        Kembalikan URL publik, atau None kalau gagal."""
        if not self.token or not self.store_base:
            return None
        url = "https://blob.vercel-storage.com/%s" % key
        headers = {"Authorization": "Bearer " + self.token,
                   "Content-Type": content_type,
                   "x-api-version": "7",
                   "x-add-random-suffix": "0"}
        try:
            req = urllib.request.Request(url, data=data, headers=headers,
                                         method="PUT")
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()
            return "%s/%s" % (self.store_base, key)
        except Exception:
            return None


def _make_store():
    token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    if token:
        return BlobStore(token,
                         os.environ.get("BLOB_STORE_BASE", "").strip())
    return MemoryStore()


STORE = _make_store()

# Preferensi bahasa per chat (cache di memori; sumber benar adalah state
# user di STORE, dimuat sekali lalu di-cache).
PREFS = {}

# ---------------------------------------------------------------- XP/badge
XP_PER_CHECK = 10
XP_PER_LEVEL = 100


def level_for_xp(xp):
    return xp // XP_PER_LEVEL + 1


BADGES = [
    {"id": "first", "emoji": "🐣", "name": "Cek Pertama",
     "name_en": "First Check",
     "check": lambda s: s["checks"] >= 1},
    {"id": "hunter10", "emoji": "🔍", "name": "Pemburu Klaim",
     "name_en": "Claim Hunter",
     "check": lambda s: s["checks"] >= 10},
    {"id": "detective50", "emoji": "🕵️", "name": "Detektif Klaim",
     "name_en": "Claim Detective",
     "check": lambda s: s["checks"] >= 50},
    {"id": "master100", "emoji": "👑", "name": "Master Verifikator",
     "name_en": "Master Verifier",
     "check": lambda s: s["checks"] >= 100},
    {"id": "streak3", "emoji": "🔥", "name": "Streak 3 Hari",
     "name_en": "3-Day Streak",
     "check": lambda s: s["streak"] >= 3},
    {"id": "streak7", "emoji": "🔥🔥", "name": "Streak 7 Hari",
     "name_en": "7-Day Streak",
     "check": lambda s: s["streak"] >= 7},
]


def badge_name(b, lang):
    """Nama badge sesuai bahasa balasan (default EN; 'name' = Indonesia)."""
    if lang == "id":
        return b["name"]
    return b.get("name_en", b["name"])

BADGE_BY_ID = {b["id"]: b for b in BADGES}


def _today():
    return datetime.now(timezone.utc).date()


def new_state():
    return {"xp": 0, "checks": 0, "streak": 0, "last_check": None,
            "badges": [], "lang": None}


def load_state(chat_id):
    st = STORE.get_user(chat_id)
    if not isinstance(st, dict):
        return new_state()
    base = new_state()
    base.update({k: v for k, v in st.items() if k in base})
    return base


def record_check(chat_id):
    """+10 XP + update streak + badge. Kembalikan (state, badge_baru)."""
    st = load_state(chat_id)
    st["checks"] += 1
    st["xp"] += XP_PER_CHECK
    today = _today()
    last = st.get("last_check")
    if last == today.isoformat():
        pass
    elif last == (today - timedelta(days=1)).isoformat():
        st["streak"] += 1
    else:
        st["streak"] = 1
    st["last_check"] = today.isoformat()
    new_badges = []
    for b in BADGES:
        if b["id"] not in st["badges"] and b["check"](st):
            st["badges"].append(b["id"])
            new_badges.append(b)
    STORE.save_user(chat_id, st)
    return st, new_badges


def set_lang(chat_id, code):
    PREFS[chat_id] = code
    st = load_state(chat_id)
    st["lang"] = code
    STORE.save_user(chat_id, st)


def resolve_lang(chat_id, text=None, is_claim=False):
    """Bahasa balasan: pilihan /lang menang; kalau belum dipilih, default
    ENGLISH (keputusan user 2 Des ~21:48 WIB — dulu default Indonesia +
    klaim ikut bahasa klaim)."""
    if chat_id in PREFS:
        return PREFS[chat_id]
    st = STORE.get_user(chat_id)
    if st and st.get("lang") in LANG_NAMES:
        PREFS[chat_id] = st["lang"]
        return st["lang"]
    return "en"


def t(lang, key):
    return T.get(lang, T["en"]).get(key, T["en"][key])


# ------------------------------------------------------------------ feed
_FEED_CACHE = None


def load_feed():
    """Arsip feed.json engine (snapshot v7, 12 vonis)."""
    global _FEED_CACHE
    if _FEED_CACHE is None:
        path = os.path.join(os.path.dirname(__file__), "feed.json")
        with open(path, encoding="utf-8") as f:
            _FEED_CACHE = json.load(f)
    return _FEED_CACHE


def feed_time_wib(feed):
    raw = (feed or {}).get("generated_at_utc", "")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        wib = dt.astimezone(timezone(timedelta(hours=7)))
        return wib.strftime("%d %b %Y %H:%M WIB")
    except Exception:
        return raw[:16] if raw else "-"


def verdict_line(v, lang):
    disp = VERDICT_I18N.get(v["verdict"], {}).get(lang, v["verdict"])
    return "%s <b>%s</b> — %s" % (
        EMOJI.get(v["verdict"], ""), html.escape(disp),
        html.escape(v.get("claim", "")))


def format_feed(feed, lang):
    verdicts = (feed or {}).get("verdicts", [])
    s = (feed or {}).get("summary", {})
    lines = ["<b>%s</b>" % html.escape(t(lang, "feed_title"))]
    if not verdicts:
        lines.append(t(lang, "feed_empty"))
        return "\n".join(lines)
    lines.append(t(lang, "feed_checked") % (
        feed_time_wib(feed), html.escape(str(feed.get("api_mode", "-")))))
    lines.append("%s: %d • %s: %d • %s: %d • %s: %d" % (
        html.escape(VERDICT_I18N["BENAR"].get(lang, "BENAR")),
        s.get("benar", 0),
        html.escape(VERDICT_I18N["SALAH"].get(lang, "SALAH")),
        s.get("salah", 0),
        html.escape(VERDICT_I18N["MENYESATKAN"].get(lang, "MENYESATKAN")),
        s.get("menyesatkan", 0),
        html.escape(VERDICT_I18N["TIDAK_DAPAT_DIVERIFIKASI"]
                    .get(lang, "TIDAK_DAPAT_DIVERIFIKASI")),
        s.get("tidak_dapat_diverifikasi", 0)))
    lines.append("")
    for v in verdicts:
        lines.append(verdict_line(v, lang))
    lines.append("")
    lines.append(CREDIT)
    return "\n".join(lines)


def format_search(feed, keyword, lang):
    kw = keyword.lower()
    hits = []
    for v in (feed or {}).get("verdicts", []):
        hay = " ".join([
            str(v.get("claim", "")),
            str((v.get("assertion") or {}).get("coin", "")),
            str((v.get("assertion") or {}).get("token", "")),
        ]).lower()
        if kw in hay:
            hits.append(v)
    if not hits:
        return t(lang, "search_empty") % html.escape(keyword)
    lines = ["<b>%s</b>" % html.escape(t(lang, "search_title")
                                       % keyword)]
    for v in hits:
        lines.append(verdict_line(v, lang))
    lines.append("")
    lines.append(CREDIT)
    return "\n".join(lines)


# ---------------------------------------------------------------- engine
def verify_claim(text, mock=False):
    """Jalankan engine untuk satu klaim teks. Kembalikan dict vonis."""
    # "lang" di sini hanya metadata (default Inggris); engine tidak
    # lagi mendeteksi bahasa klaim — petunjuk prediksi/opini dicek
    # dua bahasa sekaligus di extract_assertion (lihat kernel).
    claim = {"id": "T1", "lang": "en", "text": text}
    assertion = engine.extract_assertion(claim)
    client = engine.CoinGeckoClient(mock=mock)
    live, markets_by_id = {}, {}
    coin = assertion.get("coin")
    if coin:
        try:
            live = client.simple_price([coin])
        except Exception:
            live = {}
        try:
            mkts = client.markets([coin])
            markets_by_id = {m["id"]: m for m in mkts}
        except Exception:
            markets_by_id = {}
        if coin not in live and coin not in markets_by_id:
            try:
                res = client.search(coin)
                hits = (res or {}).get("coins", [])
                if hits:
                    nid = hits[0]["id"]
                    try:
                        p = client.simple_price([nid])
                        if nid in p:
                            live[coin] = p[nid]
                    except Exception:
                        pass
                    try:
                        for m in client.markets([nid]):
                            markets_by_id[coin] = m
                    except Exception:
                        pass
            except Exception:
                pass
    r = engine.evaluate(assertion, live, markets_by_id)
    return {
        "claim": text,
        "assertion": assertion,
        "verdict": r["verdict"],
        "confidence": r["confidence"],
        "explanation_id": r["explanation_id"],
        "explanation_en": r["explanation_en"],
        "evidence": r["evidence"],
        "api_mode": client.api_mode,
    }


def share_url(result, lang):
    """Link share ke X untuk satu vonis (intent tweet, teks pendek)."""
    v = result["verdict"]
    disp = VERDICT_I18N.get(v, {}).get(lang, v)
    claim = result["claim"]
    if len(claim) > 110:
        claim = claim[:107] + "..."
    live = ""
    if result["evidence"]:
        e0 = result["evidence"][0]
        live = " — live %s" % e0.get("live_value", "")
    text = "%s %s (%d%%): %s%s. via tracklizard" % (
        EMOJI.get(v, ""), disp, int(round(result["confidence"] * 100)),
        claim, live)
    return ("https://twitter.com/intent/tweet?text="
            + urllib.parse.quote(text))


def format_reply(result, lang, state=None, new_badges=None):
    """Vonis -> (teks balasan Telegram, reply_markup atau None).

    Teks sudah di-escape (HTML). reply_markup berisi tombol share ke X.
    """
    claim = result["claim"]
    if len(claim) > 300:
        claim = claim[:297] + "..."
    claim = html.escape(claim)
    v = result["verdict"]
    disp = VERDICT_I18N.get(v, {}).get(lang, v)
    if lang == "id":
        expl = result["explanation_id"]
    elif lang == "en":
        expl = result["explanation_en"]
    else:
        expl = result["explanation_en"]
    lines = [
        "<b>%s</b>" % html.escape(t(lang, "result_title")),
        "",
        "%s: “%s”" % (html.escape(t(lang, "claim")), claim),
        "%s: <b>%s</b> %s (%s %d%%)"
        % (html.escape(t(lang, "verdict")), html.escape(disp),
           EMOJI.get(v, ""), html.escape(t(lang, "confidence")),
           int(round(result["confidence"] * 100))),
        "",
        html.escape(expl),
    ]
    note = t(lang, "expl_note")
    if note:
        lines.append(html.escape(note))
    for ev in result["evidence"]:
        lines.append("")
        lines.append(
            "%s: %s live <b>%s</b>, %s %s — <code>%s</code>"
            % (html.escape(t(lang, "evidence")),
               html.escape(str(ev.get("metric", ""))),
               html.escape(str(ev.get("live_value", ""))),
               html.escape(t(lang, "claim").lower()),
               html.escape(str(ev.get("claimed_value", ""))),
               html.escape(str(ev.get("api_call", "")))))
    lines.append("")
    lines.append("%s (mode %s)" % (CREDIT, result["api_mode"]))
    if state is not None:
        lvl = level_for_xp(state["xp"])
        into = state["xp"] % XP_PER_LEVEL
        lines.append("")
        lines.append(t(lang, "xp_earned")
                     % (XP_PER_CHECK, lvl, into, XP_PER_LEVEL))
        for b in (new_badges or []):
            lines.append(t(lang, "badge_new")
                         % (b["emoji"], html.escape(badge_name(b, lang))))
    markup = {"inline_keyboard": [[
        {"text": t(lang, "share_button"),
         "url": share_url(result, lang)}]]}
    return "\n".join(lines), markup


# ------------------------------------------------------- kartu vonis (foto)
# Webhook TIDAK PERNAH memegang token bot, jadi kartu tidak bisa dikirim
# lewat sendPhoto multipart langsung (butuh token). Jalurnya: render kartu
# dengan make_card.py -> upload PNG ke Blob publik -> balas webhook dengan
# sendPhoto yang photo-nya URL publik Blob itu. Caption membawa teks vonis
# yang sama (batas Telegram 1024 karakter). Kalau langkah apa pun gagal
# (Blob belum dikonfigurasi, render/upload gagal), do_check jatuh kembali
# ke sendMessage teks seperti biasa — cek tidak pernah gagal gara-gara kartu.
CAPTION_LIMIT = 1024
_CARD_SYMBOLS = {"bitcoin": "BTC", "solana": "SOL",
                 "apple-xstock": "AAPLx", "tesla-xstock": "TSLAx"}


def _import_make_card(path):
    spec = importlib.util.spec_from_file_location(
        "tracklizard_make_card", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_card_bases():
    """Kandidat direktori make_card.py (dipakai loader + diagnosa)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return (os.path.join(here, "assets"),
            os.path.join(here, "..", "bot", "assets"),
            os.path.join(here, "..", "assets"),
            os.path.join(os.getcwd(), "bot", "assets"),
            os.path.join(os.getcwd(), "assets"))


def _load_make_card():
    """Import make_card.py (di luar api/, ikut bundle via
    vercel.json includeFiles). Pilih salinan yang duduk di sebelah
    file aset kartu (card-background.jpg, logo.png, fonts/).
    Urutan cari: api/assets/ dulu (sebelah file ini — pola yang
    sama seperti api/site/, dijamin ikut bundle), lalu
    ../bot/assets, ../assets, lalu fallback berbasis cwd. Kalau
    tidak ada salinan lengkap, pakai salinan mana pun yang ada.
    Kembalikan modul, atau None."""
    paths = [os.path.normpath(os.path.join(b, "make_card.py"))
             for b in _make_card_bases()]
    for path in paths:
        if (os.path.isfile(path) and os.path.isfile(
                os.path.join(os.path.dirname(path),
                             "card-background.jpg"))):
            return _import_make_card(path)
    for path in paths:
        if os.path.isfile(path):
            return _import_make_card(path)
    return None


# Error render terakhir (untuk diagnosa di try_send_card).
_LAST_RENDER_ERROR = ""


def build_card_png(result):
    """Verdict result -> byte PNG kartu (desain user), atau None.
    Logika harga/change sama seperti driver polling lama (poll_test.py):
    ambil dari evidence, kalau tidak ada, satu call simple_price."""
    global _LAST_RENDER_ERROR
    mc = _load_make_card()
    if mc is None:
        return None
    coin = (result.get("assertion") or {}).get("coin")
    evs = result.get("evidence") or []
    price_ev = next((e for e in evs if e.get("metric") == "price_usd"), None)
    chg_ev = next((e for e in evs
                   if e.get("metric") == "price_change_24h_pct"), None)
    live_price = price_ev["live_value"] if price_ev else None
    chg = chg_ev["live_value"] if chg_ev else None
    if (live_price is None or chg is None) and coin:
        try:
            sp = engine.CoinGeckoClient(mock=False).simple_price([coin])
            entry = sp.get(coin) or {}
            if live_price is None and isinstance(entry.get("usd"),
                                                 (int, float)):
                live_price = entry["usd"]
            if chg is None:
                chg = entry.get("usd_24h_change")
        except Exception:
            pass
    sym = _CARD_SYMBOLS.get(coin, (coin or "-").upper())
    if isinstance(live_price, (int, float)):
        price = ("%s live: $%s" % (sym, f"{live_price:,.0f}")
                 if live_price >= 1000 else
                 "%s live: $%s" % (sym, f"{live_price:,.2f}"))
    else:
        price = "No live price"
    change = ("24h: %+.2f%%" % chg if isinstance(chg, (int, float))
              else "24h: n/a")
    tmp = os.path.join(tempfile.gettempdir(),
                       "tracklizard-card-%s.png" % uuid.uuid4().hex[:8])
    try:
        mc.make_card(result["verdict"], result["claim"], price, change,
                     "CoinGecko", int(round(result["confidence"] * 100)),
                     tmp)
        with open(tmp, "rb") as f:
            return f.read()
    except Exception as e:
        _LAST_RENDER_ERROR = "%s: %s" % (type(e).__name__, e)
        return None
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def format_photo_caption(result, lang, state=None, new_badges=None):
    """Teks vonis sebagai caption foto (batas Telegram 1024 karakter).
    Isinya sama dengan format_reply; kalau kepanjangan, baris bukti
    dibuang lalu penjelasan dipotong (teks penjelasan sudah di-escape
    jadi aman dipotong)."""
    text, _ = format_reply(result, lang, state, new_badges)
    if len(text) <= CAPTION_LIMIT:
        return text
    claim = result["claim"]
    if len(claim) > 300:
        claim = claim[:297] + "..."
    claim = html.escape(claim)
    v = result["verdict"]
    disp = VERDICT_I18N.get(v, {}).get(lang, v)
    expl = (result["explanation_id"] if lang == "id"
            else result["explanation_en"])
    expl = html.escape(expl)
    note = t(lang, "expl_note")
    if note:
        expl += "\n" + html.escape(note)
    lines = [
        "<b>%s</b>" % html.escape(t(lang, "result_title")),
        "",
        "%s: “%s”" % (html.escape(t(lang, "claim")), claim),
        "%s: <b>%s</b> %s (%s %d%%)"
        % (html.escape(t(lang, "verdict")), html.escape(disp),
           EMOJI.get(v, ""), html.escape(t(lang, "confidence")),
           int(round(result["confidence"] * 100))),
        "",
        expl,
        "",
        "%s (mode %s)" % (CREDIT, result["api_mode"]),
    ]
    if state is not None:
        lvl = level_for_xp(state["xp"])
        into = state["xp"] % XP_PER_LEVEL
        lines.append("")
        lines.append(t(lang, "xp_earned")
                     % (XP_PER_CHECK, lvl, into, XP_PER_LEVEL))
        for b in (new_badges or []):
            lines.append(t(lang, "badge_new")
                         % (b["emoji"], html.escape(badge_name(b, lang))))
    text = "\n".join(lines)
    while len(text) > CAPTION_LIMIT and len(expl) > 1:
        cut = len(text) - CAPTION_LIMIT + 1
        expl = expl[:-cut] if cut < len(expl) else ""
        if expl:
            expl = expl.rstrip() + "…"
        lines[5] = expl
        text = "\n".join(lines)
    return text[:CAPTION_LIMIT]


def _write_card_debug(text):
    """Tulis diagnosa kegagalan kartu ke Blob (teks saja, publik).
    Tidak pernah melempar — diagnosa tidak boleh merusak balasan."""
    if not isinstance(STORE, BlobStore):
        return
    try:
        STORE.put_blob("tracklizard/debug/last-card-error.txt",
                       text.encode("utf-8"), "text/plain")
    except Exception:
        pass


def try_send_card(chat_id, result, lang, state, new_badges):
    """Kartu vonis -> payload sendPhoto, atau None (fallback ke teks).
    Syarat: STORE harus BlobStore (token + store_base terpasang).
    Kalau gagal, tulis diagnosa singkat (stage + error) ke Blob
    tracklizard/debug/last-card-error.txt — balasan user tidak berubah."""
    if not isinstance(STORE, BlobStore):
        return None
    try:
        mc = _load_make_card()
        if mc is None:
            here = os.path.dirname(os.path.abspath(__file__))
            root = os.path.dirname(here)
            checked = "; ".join(
                "%s:mc=%s,bg=%s" % (
                    os.path.relpath(b, root),
                    "yes" if os.path.isfile(
                        os.path.join(b, "make_card.py")) else "no",
                    "yes" if os.path.isfile(
                        os.path.join(b, "card-background.jpg")) else "no")
                for b in _make_card_bases())
            _write_card_debug(
                "stage=loader-returned-none\n"
                "checked: %s\n"
                "time=%s" % (checked,
                             datetime.now(timezone.utc).isoformat()))
            return None
        png = build_card_png(result)
        if not png:
            _write_card_debug(
                "stage=render-failed\n"
                "error=%s\n"
                "time=%s" % (_LAST_RENDER_ERROR,
                             datetime.now(timezone.utc).isoformat()))
            return None
        ts = int(datetime.now(timezone.utc).timestamp())
        key = "tracklizard/cards/%s-%d.png" % (chat_id, ts)
        url = STORE.put_blob(key, png, "image/png")
        if not url:
            _write_card_debug(
                "stage=put-blob-falsy\n"
                "time=%s" % datetime.now(timezone.utc).isoformat())
            return None
    except Exception as e:
        _write_card_debug(
            "stage=exception\n"
            "error=%s: %s\n"
            "time=%s" % (type(e).__name__, e,
                         datetime.now(timezone.utc).isoformat()))
        return None
    _, markup = format_reply(result, lang, state, new_badges)
    payload = {"method": "sendPhoto", "chat_id": chat_id, "photo": url,
               "caption": format_photo_caption(result, lang, state,
                                               new_badges),
               "parse_mode": "HTML"}
    if markup:
        payload["reply_markup"] = markup
    return payload


def next_badge_info(state, lang):
    """Badge terkunci berikutnya + sisa syaratnya, atau ''."""
    need_map = {"first": (1, "checks"), "hunter10": (10, "checks"),
                "detective50": (50, "checks"), "master100": (100, "checks"),
                "streak3": (3, "days"), "streak7": (7, "days")}
    for b in BADGES:
        if b["id"] in state["badges"]:
            continue
        need, kind = need_map[b["id"]]
        have = state["checks"] if kind == "checks" else state["streak"]
        rem = max(need - have, 0)
        unit = (t(lang, "next_checks") if kind == "checks"
                else t(lang, "next_days")) % rem
        return t(lang, "profile_next") % (
            "%s %s" % (b["emoji"], badge_name(b, lang)), unit)
    return ""


def format_profile(chat_id, lang):
    """Profil user: XP, level, badge. Jujur soal penyimpanan sementara."""
    st = load_state(chat_id)
    lines = ["<b>%s</b>" % html.escape(t(lang, "profile_title")), ""]
    if st["checks"] == 0:
        lines.append(t(lang, "profile_empty"))
    else:
        lvl = level_for_xp(st["xp"])
        into = st["xp"] % XP_PER_LEVEL
        lines.append(t(lang, "profile_level") % lvl)
        lines.append(t(lang, "profile_xp")
                     % (st["xp"], into, XP_PER_LEVEL, lvl + 1))
        lines.append(t(lang, "profile_checks") % st["checks"])
        lines.append(t(lang, "profile_streak") % st["streak"])
        lines.append("")
        lines.append(t(lang, "profile_badges") % len(st["badges"]))
        if st["badges"]:
            for bid in st["badges"]:
                b = BADGE_BY_ID[bid]
                lines.append("%s %s" % (b["emoji"], html.escape(badge_name(b, lang))))
        else:
            lines.append(t(lang, "profile_no_badges"))
        nxt = next_badge_info(st, lang)
        if nxt:
            lines.append("")
            lines.append(nxt)
    if not STORE.persistent:
        lines.append("")
        lines.append(t(lang, "profile_temp"))
    return "\n".join(lines)


# ---------------------------------------------------------------- router
def parse_command(text):
    """-> (command, arg). Command tanpa awalan / dan tanpa @bot."""
    if not text.startswith("/"):
        return None, text
    first, _, rest = text[1:].partition(" ")
    cmd = first.split("@")[0].lower()
    return cmd, rest.strip()


def handle_update(update, mock=False):
    """Satu update Telegram -> payload sendMessage, atau None.

    Dipisah dari handler HTTP supaya bisa dites lokal tanpa server.
    mock=True memakai fixture engine (untuk tes lokal).
    """
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    if not chat_id:
        return None
    text = (msg.get("text") or "").strip()
    chat_type = chat.get("type", "private")
    # Di grup: hanya balas kalau di-mention atau perintah, biar tidak spam.
    if chat_type in ("group", "supergroup"):
        entities = msg.get("entities") or []
        mentioned = any(e.get("type") == "mention" and
                        BOT_USERNAME in
                        text[e.get("offset", 0):
                             e.get("offset", 0) + e.get("length", 0)]
                        for e in entities)
        if not mentioned and not text.startswith("/"):
            return None
    cmd, arg = parse_command(text)
    # Bahasa balasan: pilihan /lang menang; kalau belum dipilih,
    # default Inggris (keputusan user 2 Des ~21:48 WIB).
    if cmd is None and text:
        lang = resolve_lang(chat_id, text, is_claim=True)
    elif cmd == "check" and arg:
        lang = resolve_lang(chat_id, arg, is_claim=True)
    else:
        lang = resolve_lang(chat_id)

    def send(text, markup=None):
        payload = {"method": "sendMessage", "chat_id": chat_id,
                   "text": text, "parse_mode": "HTML"}
        if markup:
            payload["reply_markup"] = markup
        return payload

    def do_check(claim_text):
        """Cek klaim + catat XP. Kembalikan payload Telegram: kartu foto
        (sendPhoto) kalau bisa dibuat + diunggah, kalau tidak, teks vonis
        (sendMessage) seperti biasa."""
        try:
            result = verify_claim(claim_text, mock=mock)
        except Exception:
            return send(t(lang, "error"))
        try:
            state, new_badges = record_check(chat_id)
        except Exception:
            state, new_badges = None, []
        card = try_send_card(chat_id, result, lang, state, new_badges)
        if card:
            return card
        reply, markup = format_reply(result, lang, state, new_badges)
        return send(reply, markup)

    if not text:
        return send(t(lang, "no_text"))

    if cmd is None:
        # Pesan biasa -> cek langsung.
        return do_check(text)

    if cmd == "start":
        reply = t(lang, "welcome") + "\n\n" + t(lang, "xp_note")
    elif cmd == "help":
        reply = t(lang, "help") + "\n\n" + t(lang, "xp_note")
    elif cmd == "check":
        if not arg:
            reply = t(lang, "check_usage")
            return send(reply)
        return do_check(arg)
    elif cmd == "search":
        if not arg:
            reply = t(lang, "search_usage")
        else:
            reply = format_search(load_feed(), arg, lang)
    elif cmd == "feed":
        reply = format_feed(load_feed(), lang)
    elif cmd == "profile":
        reply = format_profile(chat_id, lang)
    elif cmd == "lang":
        code = arg.lower().strip()
        if not code:
            reply = t(lang, "lang_prompt")
        elif code in LANG_NAMES:
            set_lang(chat_id, code)
            reply = t(code, "lang_set")
        else:
            reply = t(lang, "lang_invalid")
    elif cmd == "claim":
        # TIDAK dipakai (keputusan user 2 Des 20:14 WIB) — arahkan ke /check.
        reply = t(lang, "claim_redirect")
    else:
        reply = t(lang, "help")
    return send(reply)


# ------------------------------------------------------------------ site
# Static site (/site/*) is served by THIS handler, not by Vercel's
# static file serving. Why: pyproject.toml declares
# [tool.vercel] entrypoint = "api.webhook:handler", so Vercel routes
# EVERY request to this handler (verified live 3 Dec: /site/,
# /site/index.html and even /nonexistent-xyz all reached do_GET and
# got the health JSON). Static files in site/ are therefore never
# served by the platform.
# The site files live in site/ at the repo root (canonical copy) and are
# ALSO copied to api/site/ (same directory as this file, guaranteed to
# be inside the function bundle); vercel.json adds includeFiles
# "site/**" so the root copy is bundled too. Keep both copies identical.
SITE_FILES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "feed.json": "application/json; charset=utf-8",
    "logo.png": "image/png",
    "fonts/Bebas-Regular.ttf": "font/ttf",
    "fonts/Roboto-Regular.ttf": "font/ttf",
    "fonts/Roboto-Bold.ttf": "font/ttf",
}


def _site_file_path(name):
    """Locate a site file inside the function bundle, or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.join(here, "site"),
                 os.path.join(here, "..", "site")):
        path = os.path.normpath(os.path.join(base, name))
        if os.path.isfile(path):
            return path
    return None


def _serve_site_file(handler, name):
    path = _site_file_path(name)
    if path is None:
        body = json.dumps({"ok": False,
                           "error": "site file not found"}).encode("utf-8")
        handler.send_response(404)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return
    with open(path, "rb") as f:
        data = f.read()
    handler.send_response(200)
    handler.send_header("Content-Type", SITE_FILES[name])
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _serve_json(handler, status, payload):
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # /site and /site/ -> index.html; /site/<known file> -> the file.
        # Anything else keeps the old behaviour (health JSON).
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/site", "/site/"):
            _serve_site_file(self, "index.html")
            return
        if path.startswith("/site/"):
            name = path[len("/site/"):]
            if name in SITE_FILES:
                _serve_site_file(self, name)
                return
            _serve_json(self, 404, {"ok": False, "error": "not found"})
            return
        _serve_json(self, 200, {"ok": True, "bot": BOT_NAME})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            update = json.loads(raw.decode("utf-8"))
        except Exception:
            update = {}
        payload = handle_update(update) or {}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        # Jangan log isi pesan (bisa berisi klaim user); Vercel tetap
        # mencatat akses dasar. Sengaja diam.
        pass
