# Long Tail Claim Verifier v1 — verification engine
# Hackathon: CoinGecko "Long Tail" (Superteam), track AI Agents
# Product: agen verifikator klaim kripto.
#   - Tempel klaim/post X -> vonis Benar / Salah / Menyesatkan /
#     Tidak dapat diverifikasi + skor kepercayaan + bukti
#     (tiap angka tertaut ke API call-nya) + penjelasan.
#   - Andalan v1: feed klaim viral terverifikasi otomatis 24/7
#     (di sini diwakili 12 klaim sampel; feed live menyusul).
#   - Bahasa v1: Indonesia + Inggris (Mandarin/Jepang menyusul).
#   - Kredit wajib: "Data by Coingecko API".
#
# Runs on Kaggle CPU. Single self-contained file (stdlib only).
# CoinGecko key: dibaca dari env COINGECKO_API_KEY (Kaggle secret,
# dibuat user di website Kaggle). Kalau tidak ada -> endpoint publik
# tanpa key. NILAI KEY TIDAK PERNAH DI-PRINT.
#
# Usage lokal (validasi):  python3 claim_verifier_kernel.py --mock
# Usage Kaggle:            python3 claim_verifier_kernel.py

import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timezone

CREDIT = "Data by Coingecko API"

# ---------------------------------------------------------------- claims
# 12 klaim sampel: campur benar/salah, soal BTC, SOL, saham tokenisasi.
# C11/C12 sengaja tidak bisa dicek (prediksi/opini) -> UNVERIFIABLE.
SAMPLE_CLAIMS = [
    {"id": "C01", "lang": "id",
     "text": "Harga Bitcoin di atas $50.000"},
    {"id": "C02", "lang": "id",
     "text": "Harga Solana di bawah $1"},
    {"id": "C03", "lang": "id",
     "text": "Bitcoin naik lebih dari 50% dalam 24 jam terakhir"},
    {"id": "C04", "lang": "id",
     "text": "Bitcoin adalah kripto nomor 1 berdasarkan market cap"},
    {"id": "C05", "lang": "id",
     "text": "Harga Solana naik dalam 24 jam terakhir"},
    {"id": "C06", "lang": "id",
     "text": "Harga saham tokenisasi Apple (AAPLx) di atas $10.000"},
    {"id": "C07", "lang": "id",
     "text": "Market cap Bitcoin di atas $1 triliun"},
    {"id": "C08", "lang": "id",
     "text": "Harga saham tokenisasi Tesla (TSLAx) di bawah $10"},
    {"id": "C09", "lang": "id",
     "text": "Market cap Solana di atas $10 miliar"},
    {"id": "C10", "lang": "en",
     "text": "Bitcoin price is $100,000"},
    {"id": "C11", "lang": "id",
     "text": "Bitcoin akan mencapai $200.000 bulan depan"},
    {"id": "C12", "lang": "id",
     "text": "Solana adalah proyek yang paling bagus"},
]

# Token yang dikenal v1: nama/symbol -> CoinGecko id.
KNOWN_TOKENS = {
    "bitcoin": "bitcoin", "btc": "bitcoin",
    "solana": "solana", "sol": "solana",
    "aaplx": "apple-xstock", "apple": "apple-xstock",
    "tslax": "tesla-xstock", "tesla": "tesla-xstock",
}

# ------------------------------------------------------------------ mock
# Fixture untuk validasi lokal (VM kena 429 CoinGecko, jadi pipeline
# diuji lokal dengan data tiruan; kernel di Kaggle memakai data live).
MOCK_PRICE = {
    "bitcoin": {"usd": 92000.0, "usd_24h_change": 2.3,
                "usd_market_cap": 1830000000000.0, "usd_24h_vol": 45000000000.0},
    "solana": {"usd": 145.0, "usd_24h_change": -1.8,
               "usd_market_cap": 78000000000.0, "usd_24h_vol": 3200000000.0},
    "apple-xstock": {"usd": 268.0, "usd_24h_change": 0.4,
              "usd_market_cap": 120000000.0, "usd_24h_vol": 5000000.0},
    "tesla-xstock": {"usd": 385.0, "usd_24h_change": 1.1,
              "usd_market_cap": 95000000.0, "usd_24h_vol": 8000000.0},
}
MOCK_MARKETS = [
    {"id": "bitcoin", "symbol": "btc", "current_price": 92000.0,
     "market_cap": 1830000000000.0, "market_cap_rank": 1,
     "price_change_percentage_24h": 2.3},
    {"id": "solana", "symbol": "sol", "current_price": 145.0,
     "market_cap": 78000000000.0, "market_cap_rank": 6,
     "price_change_percentage_24h": -1.8},
    {"id": "apple-xstock", "symbol": "aaplx", "current_price": 268.0,
     "market_cap": 120000000.0, "market_cap_rank": 412,
     "price_change_percentage_24h": 0.4},
    {"id": "tesla-xstock", "symbol": "tslax", "current_price": 385.0,
     "market_cap": 95000000.0, "market_cap_rank": 487,
     "price_change_percentage_24h": 1.1},
]

# ------------------------------------------------------------- api client
PUBLIC_BASE = "https://api.coingecko.com/api/v3"
PRO_BASE = "https://pro-api.coingecko.com/api/v3"


def _read_coingecko_key():
    """Baca key CoinGecko. Secret yang di-attach di panel Secrets Kaggle
    TIDAK jadi env var otomatis — harus dibaca lewat kaggle_secrets.
    Fallback ke env var (untuk jalan lokal / CI)."""
    try:
        from kaggle_secrets import UserSecretsClient
        v = UserSecretsClient().get_secret("COINGECKO_API_KEY")
        if v:
            return v.strip()
    except Exception:
        pass
    return os.environ.get("COINGECKO_API_KEY", "").strip()


class CoinGeckoClient:
    """Client minimal CoinGecko. Mode: pro/demo/public. Retry + backoff.

    api_mode dicatat di feed; key TIDAK PERNAH masuk log/output.
    """

    def __init__(self, mock=False):
        self.mock = mock
        self.api_calls = []  # string endpoint (tanpa key) untuk evidence
        self.api_mode = "mock" if mock else "public"
        self.key = _read_coingecko_key()
        self.base = PUBLIC_BASE
        self.headers = {"Accept": "application/json",
                        "User-Agent": "longtail-claim-verifier/1.0"}
        if self.key:
            # Key format CG-... = Pro API. Coba pro dulu, fallback demo.
            self.base = PRO_BASE
            self.headers["x-cg-pro-api-key"] = self.key
            self.api_mode = "pro"

    def _get(self, path, params):
        url = self.base + path + "?" + urllib.parse.urlencode(params)
        shown = path + "?" + urllib.parse.urlencode(params)
        self.api_calls.append("GET " + shown)
        if self.mock:
            return self._mock_response(path, params)
        last_err = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=self.headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                last_err = "HTTP %s" % e.code
                # 401/403 di base pro -> coba sekali sebagai demo key.
                if e.code in (401, 403) and self.base == PRO_BASE and self.key:
                    self.base = PUBLIC_BASE
                    self.headers.pop("x-cg-pro-api-key", None)
                    self.headers["x-cg-demo-api-key"] = self.key
                    self.api_mode = "demo"
                    continue
                if e.code == 429:
                    wait = 20 * (attempt + 1)
                    print("[api] 429 rate limit, tunggu %ss..." % wait,
                          flush=True)
                    time.sleep(wait)
                    continue
                break
            except Exception as e:  # timeout / network
                last_err = str(e)
                time.sleep(5 * (attempt + 1))
        raise RuntimeError("CoinGecko %s gagal: %s" % (shown, last_err))

    def _mock_response(self, path, params):
        if path == "/simple/price":
            ids = params.get("ids", "").split(",")
            return {i: MOCK_PRICE[i] for i in ids if i in MOCK_PRICE}
        if path == "/coins/markets":
            ids = set(params.get("ids", "").split(","))
            return [m for m in MOCK_MARKETS if m["id"] in ids]
        if path == "/search":
            q = params.get("query", "").lower()
            hits = [m for m in MOCK_MARKETS
                    if q in m["id"] or q in m["symbol"]]
            return {"coins": [{"id": m["id"], "symbol": m["symbol"],
                               "name": m["id"]} for m in hits]}
        return {}

    def simple_price(self, ids):
        return self._get("/simple/price", {
            "ids": ",".join(ids), "vs_currencies": "usd",
            "include_24hr_change": "true",
            "include_market_cap": "true",
            "include_24hr_vol": "true"})

    def markets(self, ids):
        return self._get("/coins/markets", {
            "vs_currency": "usd", "ids": ",".join(ids),
            "price_change_percentage": "24h"})

    def search(self, query):
        return self._get("/search", {"query": query})


# ----------------------------------------------------------- number parse
MULTIPLIERS = {"triliun": 1e12, "trillion": 1e12,
               "miliar": 1e9, "billion": 1e9, "milyar": 1e9,
               "juta": 1e6, "million": 1e6}


def parse_number(raw, word=None):
    """'50.000' (ID) / '100,000' (EN) / '1' + 'triliun' -> float."""
    s = raw.strip().replace("$", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(",") > s.rfind(".") else \
            s.replace(".", "").replace(",", ".")
    elif "," in s:
        # '100,000' -> 100000 ; '2,5' -> 2.5
        parts = s.split(",")
        s = "".join(parts) if len(parts[-1]) == 3 else s.replace(",", ".")
    elif "." in s:
        parts = s.split(".")
        s = "".join(parts) if len(parts[-1]) == 3 and len(parts) > 1 \
            else s
    val = float(s)
    if word:
        val *= MULTIPLIERS.get(word.lower(), 1)
    return val


NUM_RE = r"(\d[\d.,]*)\s*(triliun|trillion|miliar|milyar|billion|juta|million)?"

# ------------------------------------------------------------ extraction
UNVERIFIABLE_HINTS_ID = ["akan ", "bulan depan", "tahun depan", "prediksi",
                         "paling bagus", "terbaik", "sebaiknya", "ramalan"]
UNVERIFIABLE_HINTS_EN = ["will ", "next month", "next year", "prediction",
                         "best", "should buy", "forecast"]


def find_token(text):
    low = text.lower()
    m = re.search(r"\(([A-Za-z]{2,10})\)", text)
    if m and m.group(1).lower() in KNOWN_TOKENS:
        return KNOWN_TOKENS[m.group(1).lower()], m.group(1)
    for name in ("bitcoin", "solana", "apple", "tesla",
                 "aaplx", "tslax", "btc", "sol"):
        if re.search(r"\b" + name + r"\b", low):
            return KNOWN_TOKENS[name], name
    return None, None


def extract_assertion(claim):
    """Klaim teks -> assertion terstruktur, atau None (tidak bisa dicek)."""
    text = claim["text"]
    low = text.lower()
    # Petunjuk prediksi/opini dicek dua bahasa sekaligus (ID + EN):
    # engine ini bilingual — semua pola ekstraksi cocok untuk kedua
    # bahasa — jadi tidak ada lagi deteksi bahasa klaim. Field "lang"
    # di dict klaim hanya metadata (default "en"), tidak memengaruhi
    # parsing (keputusan user 2 Des ~21:48 WIB: default Inggris).
    hints = UNVERIFIABLE_HINTS_ID + UNVERIFIABLE_HINTS_EN
    if any(h in low for h in hints):
        return {"kind": "unverifiable",
                "reason": "prediction_or_opinion"}
    cg_id, token = find_token(text)
    if not cg_id:
        return {"kind": "unverifiable", "reason": "no_token_found"}

    # Rank market cap: "nomor 1 berdasarkan market cap" / "ranked #1"
    m = re.search(r"nomor\s+(\d+)\s+berdasarkan market cap", low) or \
        re.search(r"rank(?:ed)?\s*#?(\d+)\b.*?market cap", low) or \
        re.search(r"peringkat\s+(\d+)\b.*?market cap", low)
    if m:
        return {"kind": "rank", "coin": cg_id, "token": token,
                "claimed_rank": int(m.group(1))}

    # Perubahan % 24 jam: "naik lebih dari 50% dalam 24 jam"
    m = re.search(r"(naik|turun|up|down)\s+(?:lebih dari|more than|kurang dari|less than)?\s*"
                  + NUM_RE + r"\s*%\s*dalam 24 jam", low) or \
        re.search(r"(up|down)\s+(?:more than|less than)?\s*"
                  + NUM_RE + r"%\s*in (?:the )?last 24", low)
    if m:
        direction = "up" if m.group(1) in ("naik", "up") else "down"
        return {"kind": "change_pct", "coin": cg_id, "token": token,
                "direction": direction,
                "claimed_pct": parse_number(m.group(2), m.group(3))}

    # Arah saja: "harga Solana naik dalam 24 jam terakhir"
    m = re.search(r"(naik|turun)\s+dalam 24 jam", low) or \
        re.search(r"(rose|fell|up|down)\s+in (?:the )?last 24", low)
    if m:
        direction = "up" if m.group(1) in ("naik", "rose", "up") else "down"
        return {"kind": "direction", "coin": cg_id, "token": token,
                "direction": direction}

    # Market cap: "market cap Bitcoin di atas $1 triliun"
    m = re.search(r"market cap.*?(di atas|di bawah|above|below)\s*\$?"
                  + NUM_RE, low) or \
        re.search(r"market cap.*?(above|below)\s*\$?" + NUM_RE, low)
    if m:
        above = m.group(1) in ("di atas", "above")
        return {"kind": "market_cap", "coin": cg_id, "token": token,
                "above": above,
                "claimed": parse_number(m.group(2), m.group(3))}

    # Harga ambang: "harga Bitcoin di atas $50.000" / "price is above $X"
    m = re.search(r"(di atas|di bawah|above|below)\s*\$?" + NUM_RE, low)
    if m:
        above = m.group(1) in ("di atas", "above")
        return {"kind": "price_threshold", "coin": cg_id, "token": token,
                "above": above,
                "claimed": parse_number(m.group(2), m.group(3))}

    # Harga sama dengan: "Bitcoin price is $100,000"
    m = re.search(r"price is\s*\$?" + NUM_RE, low) or \
        re.search(r"harga.*?adalah\s*\$?" + NUM_RE, low)
    if m:
        return {"kind": "price_equal", "coin": cg_id, "token": token,
                "claimed": parse_number(m.group(1), m.group(2))}

    return {"kind": "unverifiable", "reason": "no_checkable_pattern"}

# ------------------------------------------------------------- evaluation
# Vonis: BENAR / SALAH / MENYESATKAN / TIDAK_DAPAT_DIVERIFIKASI.
# Band toleransi: harga/market cap 2% (benar) - 10% (menyesatkan);
# perubahan %: +/-2 poin (benar) - +/-5 poin (menyesatkan).

def band_verdict(diff_ratio, tight=0.02, wide=0.10):
    """diff_ratio = |live-klaim|/klaim. -> (verdict, confidence)."""
    if diff_ratio <= tight:
        return "BENAR", 0.90
    if diff_ratio <= wide:
        return "MENYESATKAN", 0.65
    return "SALAH", 0.90


def evaluate(assertion, live, markets_by_id):
    """assertion + data live -> verdict dict (tanpa teks klaim)."""
    kind = assertion["kind"]
    now = datetime.now(timezone.utc).isoformat()
    if kind == "unverifiable":
        why = assertion.get("reason", "")
        return {
            "verdict": "TIDAK_DAPAT_DIVERIFIKASI", "confidence": 0.55,
            "evidence": [],
            "explanation_id": "Klaim ini tidak bisa dicek dari data pasar "
            "live (prediksi/opini, atau polanya belum didukung v1).",
            "explanation_en": "This claim cannot be checked against live "
            "market data (prediction/opinion, or pattern not yet "
            "supported in v1).",
            "checked_at_utc": now}

    coin = assertion["coin"]
    entry = (live or {}).get(coin)
    mkt = (markets_by_id or {}).get(coin)
    if not entry and not mkt:
        return {
            "verdict": "TIDAK_DAPAT_DIVERIFIKASI", "confidence": 0.50,
            "evidence": [],
            "explanation_id": "Data live untuk %s tidak didapat dari "
            "CoinGecko saat pengecekan." % coin,
            "explanation_en": "Live data for %s could not be retrieved "
            "from CoinGecko at check time." % coin,
            "checked_at_utc": now}

    price = entry.get("usd") if entry else None
    chg = entry.get("usd_24h_change") if entry else None
    mcap = entry.get("usd_market_cap") if entry else None
    if price is None and mkt:
        price = mkt.get("current_price")
    if chg is None and mkt:
        chg = mkt.get("price_change_percentage_24h")
    if mcap is None and mkt:
        mcap = mkt.get("market_cap")
    rank = mkt.get("market_cap_rank") if mkt else None

    def ev(metric, live_val, claimed_val, call):
        return {"metric": metric, "live_value": live_val,
                "claimed_value": claimed_val, "source": CREDIT,
                "api_call": call}

    price_call = ("GET /api/v3/simple/price?ids=%s&vs_currencies=usd"
                  "&include_24hr_change=true" % coin)
    markets_call = ("GET /api/v3/coins/markets?vs_currency=usd&ids=%s"
                    "&price_change_percentage=24h" % coin)
    tok = assertion.get("token", coin)

    if kind == "price_threshold":
        claimed, above = assertion["claimed"], assertion["above"]
        if price is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Harga live tidak tersedia.",
                    "explanation_en": "Live price unavailable.",
                    "checked_at_utc": now}
        holds = price >= claimed if above else price <= claimed
        arah = "di atas" if above else "di bawah"
        if holds:
            v, c = "BENAR", 0.90
        else:
            v, c = band_verdict(abs(price - claimed) / claimed)
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("price_usd", price, claimed, price_call)],
            "explanation_id": "Harga live %s adalah $%s, sedangkan klaim "
            "menyebut %s $%s." % (tok, fmt(price), arah, fmt(claimed)),
            "explanation_en": "Live price of %s is $%s, while the claim "
            "says %s $%s." % (tok, fmt(price), "above" if above else "below",
                              fmt(claimed)),
            "checked_at_utc": now}

    if kind == "price_equal":
        claimed = assertion["claimed"]
        if price is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Harga live tidak tersedia.",
                    "explanation_en": "Live price unavailable.",
                    "checked_at_utc": now}
        v, c = band_verdict(abs(price - claimed) / claimed,
                            tight=0.05, wide=0.15)
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("price_usd", price, claimed, price_call)],
            "explanation_id": "Harga live %s adalah $%s, klaim menyebut "
            "$%s." % (tok, fmt(price), fmt(claimed)),
            "explanation_en": "Live price of %s is $%s, claim says $%s."
            % (tok, fmt(price), fmt(claimed)),
            "checked_at_utc": now}

    if kind == "market_cap":
        claimed, above = assertion["claimed"], assertion["above"]
        if mcap is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Market cap live tidak tersedia.",
                    "explanation_en": "Live market cap unavailable.",
                    "checked_at_utc": now}
        holds = mcap >= claimed if above else mcap <= claimed
        arah = "di atas" if above else "di bawah"
        if holds:
            v, c = "BENAR", 0.90
        else:
            v, c = band_verdict(abs(mcap - claimed) / claimed)
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("market_cap_usd", mcap, claimed, price_call)],
            "explanation_id": "Market cap live %s adalah $%s, sedangkan "
            "klaim menyebut %s $%s." % (tok, fmt(mcap), arah, fmt(claimed)),
            "explanation_en": "Live market cap of %s is $%s, while the "
            "claim says %s $%s." % (tok, fmt(mcap),
                                    "above" if above else "below",
                                    fmt(claimed)),
            "checked_at_utc": now}

    if kind == "change_pct":
        claimed, direction = assertion["claimed_pct"], assertion["direction"]
        if chg is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Perubahan 24 jam tidak tersedia.",
                    "explanation_en": "24h change unavailable.",
                    "checked_at_utc": now}
        live_abs = abs(chg)
        sign_ok = (chg >= 0) if direction == "up" else (chg < 0)
        if sign_ok and abs(live_abs - claimed) <= 2:
            v, c = "BENAR", 0.85
        elif sign_ok and abs(live_abs - claimed) <= 5:
            v, c = "MENYESATKAN", 0.65
        elif not sign_ok:
            v, c = "SALAH", 0.90
        else:
            v, c = "SALAH", 0.85
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("price_change_24h_pct", round(chg, 2),
                             claimed if direction == "up" else -claimed,
                             price_call)],
            "explanation_id": "Perubahan harga %s 24 jam terakhir adalah "
            "%s%%, klaim menyebut %s %s%%." % (
                tok, round(chg, 2),
                "naik" if direction == "up" else "turun", claimed),
            "explanation_en": "%s changed %s%% in the last 24h, claim "
            "says %s %s%%." % (tok, round(chg, 2),
                               "up" if direction == "up" else "down",
                               claimed),
            "checked_at_utc": now}

    if kind == "direction":
        direction = assertion["direction"]
        if chg is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Perubahan 24 jam tidak tersedia.",
                    "explanation_en": "24h change unavailable.",
                    "checked_at_utc": now}
        sign_ok = (chg >= 0) if direction == "up" else (chg < 0)
        if abs(chg) < 0.5:
            v, c = "MENYESATKAN", 0.60
        elif sign_ok:
            v, c = "BENAR", 0.85
        else:
            v, c = "SALAH", 0.85
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("price_change_24h_pct", round(chg, 2),
                             "up" if direction == "up" else "down",
                             price_call)],
            "explanation_id": "Perubahan harga %s 24 jam terakhir adalah "
            "%s%%, klaim menyebut harga %s." % (
                tok, round(chg, 2),
                "naik" if direction == "up" else "turun"),
            "explanation_en": "%s changed %s%% in the last 24h, claim "
            "says price went %s." % (tok, round(chg, 2), direction),
            "checked_at_utc": now}

    if kind == "rank":
        claimed = assertion["claimed_rank"]
        if rank is None:
            return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI",
                    "confidence": 0.50, "evidence": [],
                    "explanation_id": "Peringkat market cap tidak tersedia.",
                    "explanation_en": "Market cap rank unavailable.",
                    "checked_at_utc": now}
        if rank == claimed:
            v, c = "BENAR", 0.95
        elif abs(rank - claimed) == 1:
            v, c = "MENYESATKAN", 0.65
        else:
            v, c = "SALAH", 0.90
        return {
            "verdict": v, "confidence": c,
            "evidence": [ev("market_cap_rank", rank, claimed,
                             markets_call)],
            "explanation_id": "Peringkat market cap live %s adalah #%s, "
            "klaim menyebut #%s." % (tok, rank, claimed),
            "explanation_en": "Live market cap rank of %s is #%s, claim "
            "says #%s." % (tok, rank, claimed),
            "checked_at_utc": now}

    return {"verdict": "TIDAK_DAPAT_DIVERIFIKASI", "confidence": 0.50,
            "evidence": [],
            "explanation_id": "Pola klaim belum didukung v1.",
            "explanation_en": "Claim pattern not yet supported in v1.",
            "checked_at_utc": now}


def fmt(x):
    if x is None:
        return "n/a"
    if abs(x) >= 1e12:
        return "%.2fT" % (x / 1e12)
    if abs(x) >= 1e9:
        return "%.2fB" % (x / 1e9)
    if abs(x) >= 1e6:
        return "%.2fM" % (x / 1e6)
    if abs(x) >= 1000:
        return "%s" % f"{x:,.0f}"
    return "%s" % f"{x:,.2f}"


# ------------------------------------------------------------------- feed
def build_feed(mock=False):
    client = CoinGeckoClient(mock=mock)
    print("[engine] api_mode=%s (key %s)" % (
        client.api_mode, "terpasang" if client.key else "tidak ada"),
        flush=True)

    # 1) Ekstrak assertion dari semua klaim dulu -> kumpulkan coin unik.
    parsed = []
    needed = set()
    for claim in SAMPLE_CLAIMS:
        a = extract_assertion(claim)
        parsed.append((claim, a))
        if a.get("coin"):
            needed.add(a["coin"])

    # 2) Ambil data live secukupnya: 1 call simple/price + 1 call markets.
    live, markets_by_id = {}, {}
    if needed:
        ids = sorted(needed)
        try:
            live = client.simple_price(ids)
            print("[engine] simple/price OK: %s" % sorted(live.keys()),
                  flush=True)
        except Exception as e:
            print("[engine] simple/price GAGAL: %s" % e, flush=True)
        try:
            mkts = client.markets(ids)
            markets_by_id = {m["id"]: m for m in mkts}
            print("[engine] coins/markets OK: %s" % sorted(markets_by_id),
                  flush=True)
        except Exception as e:
            print("[engine] coins/markets GAGAL: %s" % e, flush=True)
        # Token yang tidak ketemu di markets -> coba /search (mis. id
        # saham tokenisasi berubah), lalu ambil markets untuk id baru.
        missing = [c for c in ids if c not in markets_by_id and c in live]
        missing += [c for c in ids if c not in markets_by_id
                    and c not in live]
        for coin in sorted(set(missing)):
            try:
                res = client.search(coin)
                hits = (res or {}).get("coins", [])
                if hits:
                    new_id = hits[0]["id"]
                    print("[engine] search %s -> %s" % (coin, new_id),
                          flush=True)
                    # Simpan hasil di bawah KUNCI ASLI (coin), karena
                    # evaluate() mencari dengan kunci itu.
                    try:
                        p = client.simple_price([new_id])
                        if new_id in p:
                            live[coin] = p[new_id]
                    except Exception as e:
                        print("[engine] price %s GAGAL: %s" % (new_id, e),
                              flush=True)
                    mkts = client.markets([new_id])
                    for m in mkts:
                        markets_by_id[coin] = m
            except Exception as e:
                print("[engine] search %s GAGAL: %s" % (coin, e), flush=True)

    # 3) Nilai tiap klaim.
    verdicts = []
    for claim, a in parsed:
        r = evaluate(a, live, markets_by_id)
        verdicts.append({
            "id": claim["id"], "claim": claim["text"],
            "claim_lang": claim["lang"],
            "assertion": {k: v for k, v in a.items()},
            "verdict": r["verdict"], "confidence": r["confidence"],
            "explanation_id": r["explanation_id"],
            "explanation_en": r["explanation_en"],
            "evidence": r["evidence"],
            "checked_at_utc": r["checked_at_utc"],
        })
        print("[%s] %s (%.2f) :: %s" % (claim["id"], r["verdict"],
                                        r["confidence"], claim["text"]),
              flush=True)

    summary = {"total": len(verdicts),
               "benar": sum(1 for v in verdicts
                            if v["verdict"] == "BENAR"),
               "salah": sum(1 for v in verdicts
                            if v["verdict"] == "SALAH"),
               "menyesatkan": sum(1 for v in verdicts
                                  if v["verdict"] == "MENYESATKAN"),
               "tidak_dapat_diverifikasi": sum(
                   1 for v in verdicts
                   if v["verdict"] == "TIDAK_DAPAT_DIVERIFIKASI")}
    feed = {
        "product": "Long Tail Claim Verifier v1",
        "credit": CREDIT,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "api_mode": client.api_mode,
        "api_calls_made": client.api_calls,
        "summary": summary,
        "verdicts": verdicts,
    }
    return feed


def main():
    mock = "--mock" in sys.argv
    out = "/kaggle/working/feed.json"
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    feed = build_feed(mock=mock)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, indent=2)
    print("[done] feed ditulis ke %s" % out, flush=True)
    print("[done] ringkasan: %s" % json.dumps(feed["summary"],
                                              ensure_ascii=False),
          flush=True)


if __name__ == "__main__":
    main()
