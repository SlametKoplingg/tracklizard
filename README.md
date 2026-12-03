# agenttrueai — Long Tail Claim Verifier (tracklizard)

An AI agent that verifies crypto claims against live CoinGecko data. Send any
claim — the agent checks it against real market data and returns a verdict
(**TRUE** / **FALSE** / **MISLEADING** / **UNVERIFIABLE**) with a confidence
score, a short explanation, and the evidence behind it.

- **Live website:** https://tracklizard.vercel.app/site/
- **Telegram bot:** [@tracklizard_bot](https://t.me/tracklizard_bot)
- **Demo video (2:19):** https://youtu.be/aki8P31crAg
- **Pitch deck:** [docs/tracklizard-pitch-deck.pptx](docs/tracklizard-pitch-deck.pptx)

Built for the **CoinGecko Long Tail Hackathon — AI Agents track
(Superteam)**. Submitted 3 Dec 2026; winners announced 22 Dec 2026.

Data by CoinGecko API.

## Screenshots

![Claim checker and verified claims feed on the live website](docs/screenshots/01-website-checker.png)

_Check your own claim on the live website — the verified claims feed sits
right below it._

![Shareable verdict card](docs/screenshots/02-verdict-card.png)

_Every verdict comes as a shareable card with the live price, the source,
and the confidence score._

![Live feed results](docs/screenshots/03-feed-results.png)

_Live feed results: 12 claims checked — 4 TRUE, 6 FALSE, 0 MISLEADING,
2 UNVERIFIABLE._

## How it works

1. A user sends a claim — on the website or to [@tracklizard_bot](https://t.me/tracklizard_bot) on Telegram.
2. The engine looks up the claim's subject in live CoinGecko data (price,
   market cap, 24h change, all-time high).
3. It returns a verdict — TRUE, FALSE, MISLEADING, or UNVERIFIABLE — with
   a confidence score, a short explanation, and the evidence it used.

Example: "Solana is below $1" → **FALSE, 90% confidence** — the live SOL
price was $71.15 at check time.

## How CoinGecko API is used

CoinGecko API is the core evidence source for every verdict — nothing is
verified from memory or guesswork. The engine queries live prices, market
caps, 24h changes, and all-time highs for the token in the claim, and the
verdict is grounded in the numbers the API returns. Tokenized stocks
(AAPLx, TSLAx) are checked the same way. The live deployment runs on a
CoinGecko Analyst plan (until 31 Dec 2026).

Data by CoinGecko API.

## How Solana is used

The agent verifies claims about Solana tokens and Solana tokenized stocks —
AAPLx and TSLAx (xStocks on Solana) — using live SOL and Solana-ecosystem
market data from CoinGecko. The demo feed includes Solana claims, and the
onchain data source is Solana's network (CoinGecko network ID `solana`).

## Telegram bot

```
start   - Start tracklizard
help    - How to use this bot
check   - Check a claim, e.g. /check Solana is below $1
search  - Search verified claims, e.g. /search Solana
feed    - Latest verified claims
lang    - Choose language (EN/ID/ZH/JA)
profile - See your XP, level, and badges
```

Plain text messages are checked directly too. There is deliberately no
`/claim` command — it was removed by design; sending it redirects to
`/check`. The default reply language is English; `/lang` switches between
English, Indonesian, Chinese, and Japanese.

## Gamification

- **XP**: +10 XP per successful check (via `/check` or a plain message).
  `/feed`, `/search`, `/lang`, and `/profile` give no XP.
- **Level**: one level per 100 XP — level = floor(XP/100) + 1.
- **Badges** (automatic, shown in `/profile`):
  - First Check — 1 check
  - Claim Hunter — 10 checks
  - Claim Detective — 50 checks
  - Master Verifier — 100 checks
  - 3-Day Streak — checks on 3 consecutive days
  - 7-Day Streak — checks on 7 consecutive days
  Streaks count by UTC date; two checks on the same day do not add to a
  streak, and a missed day resets it to 1.
- **Shareable verdict card**: every check reply includes an inline
  "Share on X" button that opens an X intent with a verdict summary
  (verdict + claim + live price + credit).

## Quick start (local)

```bash
git clone https://github.com/SlametKoplingg/tracklizard.git
cd tracklizard
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in your own keys, see below
python3 test_local.py --mock   # no network needed
python3 test_local.py --live   # uses COINGECKO_API_KEY (see below)
```

Environment variables (see `.env.example` — placeholders only, never
commit real keys; a leaked key disqualifies the entry):

- `COINGECKO_API_KEY` — CoinGecko API key used by the engine. For
  `test_local.py --live`, the key is read from `~/.coingecko/credentials`
  (mode 600) and set in-process only; it is never printed.
- `TELEGRAM_BOT_TOKEN` — bot token, used only by local tooling
  (setWebhook helper, polling tests). The deployed webhook never holds
  the token.
- `BLOB_READ_WRITE_TOKEN` + `BLOB_STORE_BASE` — Vercel Blob storage for
  persistent per-user state (XP, badges, language). Without them the
  webhook falls back to in-memory state, which is lost when the
  serverless instance is recycled.

## Deploy (Vercel)

1. Create a Vercel project named `tracklizard` from this folder.
2. Set env var `COINGECKO_API_KEY` (type **sensitive**, target
   **production**) with your CoinGecko Analyst key.
3. Create a Vercel Blob store named `tracklizard` and set env vars
   `BLOB_READ_WRITE_TOKEN` + `BLOB_STORE_BASE` (type **sensitive**,
   target **production**) so XP, badges, and language persist.
4. Deploy. The webhook URL is `https://tracklizard.vercel.app/api/webhook`.
5. Point Telegram at the webhook:

```bash
python3 telegram.py setwebhook --url https://tracklizard.vercel.app/api/webhook
python3 telegram.py getwebhookinfo
```

6. Health check: GET `https://tracklizard.vercel.app/api/webhook` must
   answer `{"ok": true, "bot": "tracklizard"}`.

## Architecture

```
api/
  webhook.py                 # Vercel serverless handler (BaseHTTPRequestHandler)
  claim_verifier_kernel.py   # verification engine (verbatim copy of kernel/)
  feed.json                  # feed snapshot v6 (12 verdicts) for /feed & /search
site/
  index.html, app.js, styles.css, feed.json   # live website
vercel.json                  # maxDuration 60s for the webhook
test_local.py                # local tests (mock + live)
TEST-REPORT.md               # test results
docs/
  tracklizard-pitch-deck.pptx
  screenshots/               # screenshots used in this README
```

How the webhook works: Telegram POSTs updates to
`https://tracklizard.vercel.app/api/webhook`. The handler runs the engine
(`verify_claim`) and replies by answering that same HTTP POST with JSON
`{"method": "sendMessage", "chat_id": ..., "text": ...}` — the official
Telegram Bot API webhook reply. One reply = one method call; the share
button is sent as `reply_markup` in that reply.

State: serverless functions are stateless, so per-user state lives
outside the function — one private JSON per user in Vercel Blob at
`tracklizard/users/<chat_id>.json` (when the Blob env vars are set),
falling back to in-memory state otherwise.

## Live status (3 Dec 2026)

- Website **live**: https://tracklizard.vercel.app/site/
- Webhook **live**: https://tracklizard.vercel.app/api/webhook
  (`getWebhookInfo` verified, 0 pending updates).
- Vercel Blob store `tracklizard` created; XP, badges, and language
  persist per user.
- 7 commands live in BotFather; mock and live local tests pass with
  0 failures (see `TEST-REPORT.md`).

## Attribution

Data by CoinGecko API.
