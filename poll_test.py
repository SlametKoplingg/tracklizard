#!/usr/bin/env python3
"""Live Telegram polling test driver for tracklizard (2 Des 2026).

Runs the SAME handle_update() as the Vercel webhook, but pulls updates with
getUpdates long-polling instead of waiting for a webhook. Lets the user test
the bot on Telegram directly BEFORE the Vercel deploy works.

After every claim check it ALSO builds the verdict card IMAGE
(assets/make_card.py, the user's own design) and sends it with sendPhoto,
right after the text card.

Usage: nohup python3 poll_test.py >> poll-test-20261202.log 2>&1 &
Stop: pkill -f poll_test.py  (only ONE instance at a time)
NOTE: start only when no webhook is set (getWebhookInfo url empty),
or Telegram will not deliver updates to polling.

State: XP/badges live in webhook.STORE (MemoryStore, in-process). A restart
wipes them, so an optional poll-test-seed.json ({"<chat_id>": {...state...}})
is loaded once on start for users missing from the store, then renamed to
*.applied so it can never re-apply and wipe earned progress.
"""
import json
import os
import sys
import time
import traceback
import urllib.parse
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "api"))
sys.path.insert(0, os.path.join(HERE, "assets"))
sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.telegram-bot-tracklizard/bin")

import webhook  # noqa: E402
import make_card  # noqa: E402
from claim_verifier_kernel import CoinGeckoClient  # noqa: E402
from telegram import (  # noqa: E402
    _call,
    dynamic_credential_entry,
    read_json_response,
    NoRedirect,
)

LOG = os.path.join(HERE, "poll-test-20261202.log")
SEED = os.path.join(HERE, "poll-test-seed.json")
SYMBOLS = {"bitcoin": "BTC", "solana": "SOL",
           "apple-xstock": "AAPLx", "tesla-xstock": "TSLAx"}


def log(msg):
    # stdout is redirected to LOG by the launcher; print only (no double
    # write — appending to the same file here used to duplicate every line).
    print("%s %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def _call_photo(chat_id, photo_path, caption):
    """sendPhoto via multipart upload. Same raw-surrogate rule as _call:
    do NOT URL-quote the surrogate."""
    entry = dynamic_credential_entry("custom.telegram-bot-tracklizard")
    surrogate = str(entry["surrogate"]).strip()
    url = "https://api.telegram.org/bot%s/sendPhoto" % surrogate
    boundary = "----tracklizard" + uuid.uuid4().hex
    body = b""
    for name, value in (("chat_id", str(chat_id)), ("caption", caption)):
        body += ("--%s\r\nContent-Disposition: form-data; "
                 "name=\"%s\"\r\n\r\n%s\r\n" % (boundary, name, value)).encode("utf-8")
    with open(photo_path, "rb") as f:
        img = f.read()
    body += ("--%s\r\nContent-Disposition: form-data; name=\"photo\"; "
             "filename=\"card.png\"\r\nContent-Type: image/png\r\n\r\n"
             % boundary).encode("utf-8")
    body += img
    body += ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
        method="POST")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as resp:
        return read_json_response(resp)


def build_card_png(result, chat_id, n):
    """Verdict result -> card PNG path (user's design, EN)."""
    coin = (result.get("assertion") or {}).get("coin")
    evs = result.get("evidence") or []
    price_ev = next((e for e in evs if e.get("metric") == "price_usd"), None)
    chg_ev = next((e for e in evs
                   if e.get("metric") == "price_change_24h_pct"), None)
    live_price = price_ev["live_value"] if price_ev else None
    chg = chg_ev["live_value"] if chg_ev else None
    if (live_price is None or chg is None) and coin:
        try:
            sp = CoinGeckoClient(mock=False).simple_price([coin])
            entry = sp.get(coin) or {}
            if live_price is None and isinstance(entry.get("usd"), (int, float)):
                live_price = entry["usd"]
            if chg is None:
                chg = entry.get("usd_24h_change")
        except Exception:
            pass
    sym = SYMBOLS.get(coin, (coin or "-").upper())
    if isinstance(live_price, (int, float)):
        price = ("%s live: $%s" % (sym, f"{live_price:,.0f}")
                 if live_price >= 1000 else
                 "%s live: $%s" % (sym, f"{live_price:,.2f}"))
    else:
        price = "No live price"
    change = ("24h: %+.2f%%" % chg if isinstance(chg, (int, float))
              else "24h: n/a")
    out = "/tmp/tracklizard-card-%s-%d.png" % (chat_id, n)
    make_card.make_card(result["verdict"], result["claim"], price, change,
                        "CoinGecko", int(round(result["confidence"] * 100)),
                        out)
    return out


def send_verdict_card(chat_id, claim_text, n):
    """Re-run the check for its structured result, render the card image,
    send it as a photo. Returns True on success."""
    try:
        result = webhook.verify_claim(claim_text, mock=False)
    except Exception:
        log("  card: verify_claim error:\n" + traceback.format_exc())
        return False
    try:
        path = build_card_png(result, chat_id, n)
    except Exception:
        log("  card: render error:\n" + traceback.format_exc())
        return False
    word = make_card.VERDICT_WORDS.get(result["verdict"].upper(),
                                       result["verdict"].upper())
    emoji = webhook.EMOJI.get(result["verdict"], "")
    claim = result["claim"]
    if len(claim) > 150:
        claim = claim[:147] + "..."
    caption = "%s %s (%d%%): %s. via tracklizard" % (
        emoji, word, int(round(result["confidence"] * 100)), claim)
    try:
        sent = _call_photo(chat_id, path, caption)
        log("  card: sent ok=%s msg=%s" % (
            sent.get("ok"), (sent.get("result") or {}).get("message_id")))
        return bool(sent.get("ok"))
    except Exception:
        log("  card: sendPhoto error:\n" + traceback.format_exc())
        return False


def load_seed():
    if not os.path.exists(SEED):
        return
    try:
        with open(SEED, encoding="utf-8") as f:
            seed = json.load(f)
        n = 0
        for chat_id, state in seed.items():
            if webhook.STORE.get_user(int(chat_id)) is None:
                webhook.STORE.save_user(int(chat_id), state)
                n += 1
        log("seeded state for %d user(s) from %s" % (n, os.path.basename(SEED)))
    except Exception:
        log("seed load failed:\n" + traceback.format_exc())
    finally:
        try:
            os.rename(SEED, SEED + ".applied")
        except Exception:
            pass


def main():
    log("poll_test starting (mock=False, live engine, image cards ON)")
    load_seed()
    offset = None
    card_n = 0
    while True:
        try:
            params = {"timeout": 25}
            if offset is not None:
                params["offset"] = offset
            res = _call("getUpdates", params)
            if not res.get("ok"):
                log("getUpdates not ok: %s" % (res,))
                time.sleep(5)
                continue
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                chat_id = (msg.get("chat") or {}).get("id")
                text = (msg.get("text") or "").strip()
                log("update %s chat=%s text=%r" % (upd["update_id"], chat_id,
                                                   text[:80]))
                try:
                    payload = webhook.handle_update(upd, mock=False)
                except Exception:
                    log("handle_update error:\n" + traceback.format_exc())
                    continue
                if not payload:
                    log("  -> no reply")
                    continue
                payload = dict(payload)
                payload.pop("method", None)
                try:
                    sent = _call("sendMessage", payload)
                    log("  -> sent ok=%s msg=%s" % (
                        sent.get("ok"),
                        (sent.get("result") or {}).get("message_id")))
                except Exception:
                    log("  sendMessage error:\n" + traceback.format_exc())
                    continue
                # Card image only for claim checks (plain text or /check).
                cmd, arg = webhook.parse_command(text)
                is_check = (cmd is None and bool(text)) or (
                    cmd == "check" and bool(arg))
                if is_check and sent.get("ok"):
                    card_n += 1
                    send_verdict_card(chat_id, arg if cmd == "check" else text,
                                      card_n)
        except Exception:
            log("loop error:\n" + traceback.format_exc())
            time.sleep(5)


if __name__ == "__main__":
    main()
