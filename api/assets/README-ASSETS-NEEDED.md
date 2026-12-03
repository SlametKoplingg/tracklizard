# api/assets/ — card assets (next to webhook.py, guaranteed in the bundle)

make_card.py (this file) is the text part, pushed via CLI.
The 5 binary siblings MUST be uploaded via the GitHub web UI
(CLI push-files rejects binaries) to this same directory:
- card-background.jpg
- logo.png
- fonts/Anton-Regular.ttf
- fonts/montserrat-v31-latin-regular.ttf
- fonts/montserrat-v31-latin-700.ttf
Source copies: repo bot/assets/ (same files, byte-identical).
Until the binaries are here, _load_make_card() skips this copy
(no card-background.jpg next to it) and the bot falls back to text.
