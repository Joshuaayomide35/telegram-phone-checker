"""
Re-verify Phone Numbers Previously Marked as Registered

The multi checker used SendCodeRequest which produced false positives (numbers
marked registered that weren't). This script re-checks using contacts.resolvePhone,
which matches the Telegram "Add Contact" UI behavior.

Supports multiple accounts for parallel processing. First run: you'll be prompted
to log in for each account. Sessions saved as reverify_session.session, reverify_session_2.session, etc.

Usage:
    python reverify_registered.py [input_csv]
    
    Default input: check_progress_registered_true.csv
    Saves progress every 100 numbers. Outputs: reverify_verified.csv, reverify_false_positives.csv, reverify_unknown.csv
"""

import asyncio
import csv
import json
import os
import sys
from typing import List, Optional, Tuple

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.tl.functions.contacts import ResolvePhoneRequest
from telethon.errors import FloodWaitError, RPCError


def load_accounts() -> List[Tuple[int, str]]:
    """Load API accounts from environment (TELEGRAM_API_ID/HASH or TELEGRAM_API_ID_1/HASH_1, etc.)."""
    accounts = []
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    if api_id and api_hash:
        accounts.append((int(api_id), api_hash))
    start = 2 if (api_id and api_hash) else 1
    idx = start
    while True:
        aid = os.getenv(f"TELEGRAM_API_ID_{idx}")
        ahash = os.getenv(f"TELEGRAM_API_HASH_{idx}")
        if not aid or not ahash:
            break
        accounts.append((int(aid), ahash))
        idx += 1
    if not accounts:
        print("Error: No API credentials in .env")
        sys.exit(1)
    return accounts


def load_phone_numbers_from_csv(path: str) -> List[str]:
    """Load phone numbers from CSV (phone_number column or first data column)."""
    numbers = []
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            phone = row.get("phone_number", "").strip() or (list(row.values())[0] if row else "")
            phone = str(phone).strip()
            if phone and phone.startswith("+"):
                numbers.append(phone)
    return list(dict.fromkeys(numbers))


async def check_phone(
    client: TelegramClient,
    phone: str,
    *,
    attempt: int = 1,
    max_attempts: int = 3,
) -> Tuple[Optional[bool], Optional[str]]:
    """
    Check single phone via contacts.resolvePhone (matches Add Contact in UI).

    Returns (result, error_msg):
      - result=True  -> definitely registered
      - result=False -> definitely not registered (phone_not_occupied)
      - result=None  -> unknown (error/timeout/rate-limit); do NOT treat as invalid
    """
    try:
        await asyncio.wait_for(
            client(ResolvePhoneRequest(phone=phone)),
            timeout=30,
        )
        return (True, None)  # Resolved = registered and findable
    except asyncio.TimeoutError:
        if attempt >= max_attempts:
            return (None, "Request timeout (max retries reached)")
        print(f"    Timeout for {phone}, retrying ({attempt}/{max_attempts})...")
        await asyncio.sleep(5)
        return await check_phone(client, phone, attempt=attempt + 1, max_attempts=max_attempts)
    except FloodWaitError as e:
        # Explicit flood limit from Telegram. Sleep, then retry a limited number of times.
        if attempt >= max_attempts:
            return (None, f"Flood wait {e.seconds}s (max retries reached)")
        print(f"    Rate limited for {phone}, waiting {e.seconds}s (attempt {attempt}/{max_attempts})...")
        await asyncio.sleep(e.seconds)
        return await check_phone(client, phone, attempt=attempt + 1, max_attempts=max_attempts)
    except RPCError as e:
        err_msg = str(e)
        err = err_msg.lower()

        # Definite "not registered" signal – safe to mark as false.
        if "phone_not_occupied" in err or "not occupied" in err:
            return (False, None)

        # Other RPC errors that look like rate limits / temporary issues.
        if any(keyword in err for keyword in ("flood", "too many requests", "limit", "wait")):
            if attempt >= max_attempts:
                return (None, f"Rate limit / flood error (max retries reached): {err_msg}")
            print(f"    Possible rate limit for {phone}: {err_msg!r} (attempt {attempt}/{max_attempts}) – backing off...")
            # Conservative extra backoff to avoid hammering the API.
            await asyncio.sleep(30)
            return await check_phone(client, phone, attempt=attempt + 1, max_attempts=max_attempts)

        # Any other RPC error -> unknown (do not classify as invalid).
        return (None, err_msg)


PROGRESS_FILE = "reverify_progress.json"
SAVE_INTERVAL = 100
# Slightly higher per-account delay to be kinder to Telegram and reduce rate limits.
DELAY_PER_ACCOUNT = 3.0

# Max seconds we are willing to sleep on a single FloodWait.
# Larger waits are treated as "unknown / rate limited" so they do NOT get
# incorrectly counted as invalid / not registered.
MAX_FLOOD_WAIT_SECONDS = int(os.getenv("TELEGRAM_MAX_FLOOD_WAIT", "90"))


def load_progress() -> Tuple[List[str], List[str], List[Tuple[str, str]]]:
    """Load previous progress if exists. Returns (verified, false_positives, unknown)."""
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            verified = data.get("verified", [])
            false_positives = data.get("false_positives", [])
            unknown = [tuple(x) for x in data.get("unknown", [])]
            return verified, false_positives, unknown
        except Exception as e:
            print(f"Warning: Could not load progress: {e}")
    return [], [], []


def save_progress(verified: List[str], false_positives: List[str], unknown: List[Tuple[str, str]]) -> None:
    """Save current progress to file."""
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "verified": verified,
                "false_positives": false_positives,
                "unknown": [[p, err] for p, err in unknown],
            }, f, indent=2)
    except Exception as e:
        print(f"Warning: Could not save progress: {e}")


async def worker(
    account_id: int,
    client: TelegramClient,
    queue: asyncio.Queue,
    verified: List[str],
    false_positives: List[str],
    unknown: List[Tuple[str, str]],
    total: int,
    lock: asyncio.Lock,
) -> None:
    """Worker: pull from queue, check phones, update shared lists."""
    try:
        while True:
            try:
                phone = await asyncio.wait_for(queue.get(), timeout=5.0)
            except asyncio.TimeoutError:
                if queue.empty():
                    break
                continue

            result, error_msg = await check_phone(client, phone)

            async with lock:
                current = len(verified) + len(false_positives) + len(unknown)
                if result is True:
                    verified.append(phone)
                    print(f"[Account {account_id}] [{current + 1}/{total}] {phone} [+] Verified registered")
                elif result is False:
                    false_positives.append(phone)
                    print(f"[Account {account_id}] [{current + 1}/{total}] {phone} [-] FALSE POSITIVE (not registered)")
                else:
                    unknown.append((phone, error_msg or "Unknown"))
                    print(f"[Account {account_id}] [{current + 1}/{total}] {phone} [?] {error_msg or 'Unknown'}")

                new_total = len(verified) + len(false_positives) + len(unknown)
                if new_total % SAVE_INTERVAL == 0:
                    save_progress(verified, false_positives, unknown)
                    print(f"  [*] Progress saved ({new_total}/{total} checked)")

            queue.task_done()
            await asyncio.sleep(DELAY_PER_ACCOUNT)
    finally:
        pass  # Client disconnected in main


async def main():
    load_dotenv()
    accounts = load_accounts()
    input_csv = sys.argv[1] if len(sys.argv) > 1 else "check_progress_registered_true.csv"

    if not os.path.exists(input_csv):
        print(f"Error: File not found: {input_csv}")
        sys.exit(1)

    numbers = load_phone_numbers_from_csv(input_csv)
    verified, false_positives, unknown = load_progress()
    processed = set(verified) | set(false_positives) | {p for p, _ in unknown}
    remaining = [p for p in numbers if p not in processed]
    total = len(numbers)

    print(f"Loaded {len(numbers)} phone numbers from {input_csv}")
    if processed:
        print(f"Resuming: {len(processed)} already checked, {len(remaining)} remaining")
    print(f"Using {len(accounts)} account(s) in parallel")
    print("Using contacts.resolvePhone (requires logged-in session)")
    print(f"Saves progress every {SAVE_INTERVAL} numbers to {PROGRESS_FILE}\n")

    if not remaining:
        print("All numbers already processed!")
    else:
        # Start all clients sequentially (avoids interleaved login prompts)
        clients: List[TelegramClient] = []
        for acc_id, (aid, ahash) in enumerate(accounts, 1):
            session = "reverify_session" if acc_id == 1 else f"reverify_session_{acc_id}"
            client = TelegramClient(session, aid, ahash, timeout=30, retry_delay=2)
            await client.start()
            clients.append(client)
            print(f"  Account {acc_id} ready")

        queue: asyncio.Queue = asyncio.Queue()
        for p in remaining:
            await queue.put(p)

        lock = asyncio.Lock()
        workers = [
            worker(acc_id, clients[acc_id - 1], queue, verified, false_positives, unknown, total, lock)
            for acc_id in range(1, len(accounts) + 1)
        ]

        try:
            await asyncio.gather(*workers, return_exceptions=True)
        except KeyboardInterrupt:
            print("\n[*] Interrupted. Saving progress...")
        finally:
            save_progress(verified, false_positives, unknown)
            for c in clients:
                await c.disconnect()

    # Save final results to CSV
    with open("reverify_verified.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["phone_number", "registered"])
        for p in verified:
            w.writerow([p, "true"])
    with open("reverify_false_positives.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["phone_number"])
        for p in false_positives:
            w.writerow([p])
    with open("reverify_unknown.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["phone_number", "error"])
        for p, err in unknown:
            w.writerow([p, err])

    print("\n" + "=" * 50)
    print("SUMMARY")
    print("=" * 50)
    print(f"Verified registered: {len(verified)}")
    print(f"False positives (not registered): {len(false_positives)}")
    print(f"Unknown/errors: {len(unknown)}")
    print("\nOutput files: reverify_verified.csv, reverify_false_positives.csv, reverify_unknown.csv")


if __name__ == "__main__":
    asyncio.run(main())
