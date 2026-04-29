# Telegram Phone Checker

Verify whether phone numbers are registered on Telegram using the official Telegram API (`auth.checkPhone` via Telethon). Supports multi-account session rotation, automatic `FLOOD_WAIT` handling, and resumable progress checkpoints.

## ⚠️ About rate limits

Telegram enforces rate limits to prevent abuse — **there is no fully unlimited, free way** to check phone numbers. This script:

- Handles `FLOOD_WAIT` automatically and waits the required time
- Supports multiple sessions for parallelism
- Adds configurable delays between requests
- Resumes from a checkpoint after interruption

The Telegram API itself is free; you just need API credentials from <https://my.telegram.org>. Excessive checking can lead to temporary or permanent restrictions on your account.

## Stack

- Python 3.9+
- [Telethon](https://github.com/LonamiWebs/Telethon) — chosen over Pyrogram because Pyrogram doesn't expose `auth.checkPhone`

## Quick start

```bash
pip install -r requirements.txt

# 1. Create API credentials at https://my.telegram.org → API development tools
# 2. Configure
cp .env.example .env
# edit .env:
#   TELEGRAM_API_ID=...
#   TELEGRAM_API_HASH=...

# 3. Add numbers to phone_numbers.txt (one per line, +E.164 format)

# 4. Run
py -3 reverify_registered.py
```

For multiple sessions running in parallel, see `MULTI_ACCOUNT_SETUP.md`.

## Programmatic usage

```python
import asyncio
from telegram_phone_checker import TelegramPhoneChecker

async def main():
    async with TelegramPhoneChecker(api_id=12345, api_hash="your_hash") as checker:
        # Single check
        result = await checker.check_phone("+1234567890")
        print(result)

        # Bulk check with delay
        phones = ["+1234567890", "+0987654321"]
        results = await checker.check_phones(phones, delay=1.0)
        for r in results:
            print(f"{r['details']['phone_number']}: {r['registered']}")

asyncio.run(main())
```

## Files

| File | Purpose |
|---|---|
| `reverify_registered.py` | Main checker (multi-session) |
| `json_to_csv.py` | Convert results JSON → CSV |
| `phone_numbers.txt` | Input list (one number per line) |
| `check_progress.json` / `.csv` | Resumable checkpoint |
| `phone_check_results_*.csv/.json` | Output |
| `reverify_session*.session` | Persisted Telethon sessions |
| `reverify_progress.json` | Reverify-pass checkpoint |
| `reverify_false_positives.csv` | Reverification of `registered=true` rows |

## Output format

```jsonc
{
  "registered": true,           // true | false | null (error)
  "error": null,                // error message if any
  "details": {
    "phone_number": "+1234567890"
  }
}
```

CSV columns: `phone_number, registered, checked_at, error`.

## Docs

- `QUICKSTART.md` — fastest path from zero to first check
- `MULTI_ACCOUNT_SETUP.md` — parallel sessions

## Troubleshooting

| Error | Fix |
|---|---|
| `Phone number is invalid` | Use E.164 format (`+<country><number>`) |
| `Rate limited` / `FLOOD_WAIT` | Increase delay between requests; reduce concurrency |
| `API credentials invalid` | Recheck `api_id`/`api_hash`; confirm app exists at my.telegram.org |

## Legal & ethics

- Only check numbers you have permission to check.
- Respect Telegram's Terms of Service.
- Don't use this for spam or harassment.
- Be mindful of jurisdictional privacy law (GDPR, CCPA, etc.) before bulk runs.

## Recommendation

Use a delay of **at least 1 second** between requests to minimize rate limiting. If you need higher throughput, run multiple sessions across multiple API credentials — but per-session limits still apply.
