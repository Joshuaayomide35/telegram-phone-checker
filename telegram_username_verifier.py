"""
Telegram Username Verifier – Exists vs Not Found (Multi-Account)

Reads usernames from an Excel file, resolves each via Telegram API using
multiple logged-in accounts in parallel. Uses the same session files as
reverify_registered.py: reverify_session.session, reverify_session_2.session, etc.

Usage:
    py -3 telegram_username_verifier.py [input.xlsx]

Default input: "telegram username  (1).xlsx" (Excel column "Username").
Output: username_verifier_exists.csv, username_verifier_not_found.csv
Progress: username_verifier_progress.json (resumable).
"""

import asyncio
import csv
import json
import os
import re
import sys
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import FloodWaitError, UsernameNotOccupiedError, UsernameInvalidError
from telethon.tl.types import (
    User,
    Channel,
    UserStatusOnline,
    UserStatusRecently,
    UserStatusLastWeek,
    UserStatusLastMonth,
    UserStatusOffline,
    UserStatusEmpty,
)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DEFAULT_INPUT = "telegram username  (1).xlsx"
PROGRESS_FILE = "username_verifier_progress.json"
EXISTS_CSV = "username_verifier_exists.csv"
NOT_FOUND_CSV = "username_verifier_not_found.csv"
# Reuse same session names as reverify_registered.py so existing sessions work
SESSION_BASE = "reverify_session"
DELAY_SECONDS = 1.5
SAVE_INTERVAL = 50


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_accounts() -> list[tuple[int, str]]:
    """Load API accounts from .env (TELEGRAM_API_ID/HASH and TELEGRAM_API_ID_2/HASH_2, ...)."""
    accounts: list[tuple[int, str]] = []
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    if api_id and api_hash:
        accounts.append((int(api_id), api_hash))
    idx = 2
    while True:
        aid = os.getenv(f"TELEGRAM_API_ID_{idx}")
        ahash = os.getenv(f"TELEGRAM_API_HASH_{idx}")
        if not aid or not ahash:
            break
        accounts.append((int(aid), ahash))
        idx += 1
    if not accounts:
        return []
    return accounts


def normalize_username(raw: str) -> Optional[str]:
    """Return username without @, or None if empty/invalid."""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip().lstrip("@")
    if not s or not re.match(r"^[a-zA-Z0-9_]{5,32}$", s):
        return None
    return s


def load_usernames_from_excel(path: str) -> list[str]:
    """Load 'Username' column from first sheet. Returns list of normalized usernames (no @)."""
    try:
        import openpyxl
    except ImportError:
        raise SystemExit("Install openpyxl: py -3 -m pip install openpyxl")

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    usernames = []
    header = None
    col_idx = None

    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, values_only=True):
        if not row:
            continue
        if header is None:
            header = row
            for i, h in enumerate(header):
                if h and str(h).strip().lower() == "username":
                    col_idx = i
                    break
            if col_idx is None:
                col_idx = 0
            continue
        if col_idx is not None and col_idx < len(row):
            u = normalize_username(str(row[col_idx]) if row[col_idx] else "")
            if u:
                usernames.append(u)
    wb.close()
    return usernames


def is_active_user_status(status) -> bool:
    """True if status is considered 'active' (online, recently, or last week)."""
    if status is None:
        return False
    return isinstance(
        status,
        (UserStatusOnline, UserStatusRecently, UserStatusLastWeek),
    )


def status_label(status) -> str:
    """Human-readable status for logging/CSV."""
    if status is None:
        return "unknown"
    if isinstance(status, UserStatusOnline):
        return "online"
    if isinstance(status, UserStatusRecently):
        return "recently"
    if isinstance(status, UserStatusLastWeek):
        return "last_week"
    if isinstance(status, UserStatusLastMonth):
        return "last_month"
    if isinstance(status, UserStatusOffline):
        return "offline"
    if isinstance(status, UserStatusEmpty):
        return "hidden"
    return type(status).__name__


async def check_username_with_client(client: TelegramClient, username: str) -> dict:
    """
    Resolve one username using the given client. Returns result dict
    (username, exists, status, error, name, active?, wait_time?).
    """
    handle = username if username.startswith("@") else f"@{username}"
    try:
        entity = await client.get_entity(handle)
        name = getattr(entity, "title", None) or getattr(entity, "first_name", "") or ""
        if getattr(entity, "last_name", None):
            name = f"{name} {entity.last_name}".strip()

        if isinstance(entity, Channel):
            return {
                "username": username,
                "exists": True,
                "active": True,
                "status": "channel",
                "error": None,
                "name": name,
            }
        if isinstance(entity, User):
            status = getattr(entity, "status", None)
            active = is_active_user_status(status)
            return {
                "username": username,
                "exists": True,
                "active": active,
                "status": status_label(status),
                "error": None,
                "name": name,
            }
        return {
            "username": username,
            "exists": True,
            "active": None,
            "status": "other",
            "error": None,
            "name": name,
        }
    except UsernameNotOccupiedError:
        return {
            "username": username,
            "exists": False,
            "status": "not_found",
            "error": "Username not occupied",
            "name": "",
        }
    except UsernameInvalidError:
        return {
            "username": username,
            "exists": False,
            "status": "invalid",
            "error": "Invalid username",
            "name": "",
        }
    except FloodWaitError as e:
        return {
            "username": username,
            "exists": None,
            "status": "",
            "error": f"FloodWait {e.seconds}s",
            "wait_time": e.seconds,
        }
    except Exception as e:
        return {
            "username": username,
            "exists": None,
            "status": "",
            "error": str(e),
            "name": "",
        }


# ---------------------------------------------------------------------------
# Verifier
# ---------------------------------------------------------------------------


class UsernameVerifier:
    """Verify Telegram usernames (exists vs not found), multi-account aware."""

    def __init__(self):
        self.results: list[dict] = []
        self.processed_count = 0
        self._lock = asyncio.Lock()

    def load_progress(self) -> bool:
        """Load previous progress if exists."""
        if not os.path.exists(PROGRESS_FILE):
            return False
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.results = data.get("results", [])
            # Backfill "exists" for progress saved by older script version
            for r in self.results:
                if "exists" not in r:
                    r["exists"] = r.get("status") not in ("not_found", "invalid")
            self.processed_count = data.get("processed_count", 0)
            print(f"Loaded progress: {self.processed_count} usernames already checked.")
            return True
        except Exception as e:
            print(f"Warning: Could not load progress: {e}")
        return False

    def save_progress(self) -> None:
        """Save current progress to JSON."""
        try:
            with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "results": self.results,
                        "processed_count": self.processed_count,
                        "last_updated": datetime.now().isoformat(),
                    },
                    f,
                    indent=2,
                    ensure_ascii=False,
                )
        except Exception as e:
            print(f"Warning: Could not save progress: {e}")

    def export_csvs(self) -> None:
        """Write exists and not_found results to CSVs."""
        exists = [r for r in self.results if r.get("exists") is True]
        not_found = [r for r in self.results if r.get("exists") is False]
        unknown = [r for r in self.results if r.get("exists") is None]

        def write_csv(path: str, rows: list[dict], fieldnames: list[str]) -> None:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                w.writeheader()
                for r in rows:
                    w.writerow({k: r.get(k, "") for k in fieldnames})

        exists_cols = ["username", "exists", "status", "error", "name", "active"]
        not_found_cols = ["username", "exists", "status", "error", "name"]
        write_csv(EXISTS_CSV, exists, exists_cols)
        write_csv(NOT_FOUND_CSV, not_found + unknown, not_found_cols)
        print(f"\nExported: {EXISTS_CSV} ({len(exists)}), {NOT_FOUND_CSV} ({len(not_found) + len(unknown)})")

    async def _worker(
        self,
        account_id: int,
        client: TelegramClient,
        queue: asyncio.Queue,
        total: int,
    ) -> None:
        """Worker: pull usernames from queue, check with this client, append result under lock."""
        try:
            while True:
                try:
                    username = await asyncio.wait_for(queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    if queue.empty():
                        break
                    continue

                while True:
                    r = await check_username_with_client(client, username)
                    if r.get("wait_time"):
                        w = r["wait_time"]
                        print(f"  [Account {account_id}] FloodWait {w}s...")
                        await asyncio.sleep(w)
                        continue
                    break

                async with self._lock:
                    self.results.append(r)
                    self.processed_count += 1
                    current = self.processed_count
                    if r.get("exists") is True:
                        print(f"[Account {account_id}] [{current}/{total}] @{username} [+] exists ({r.get('status', '')})")
                    elif r.get("exists") is False:
                        print(f"[Account {account_id}] [{current}/{total}] @{username} [-] not found ({r.get('status', '')})")
                    else:
                        print(f"[Account {account_id}] [{current}/{total}] @{username} [?] {r.get('status') or r.get('error', 'unknown')}")
                    if current % SAVE_INTERVAL == 0:
                        self.save_progress()
                        print(f"  [*] Progress saved ({current}/{total})")

                queue.task_done()
                await asyncio.sleep(DELAY_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[Account {account_id}] Worker error: {e}")

    async def run_multi(self, clients: list[TelegramClient], usernames: list[str]) -> list[dict]:
        """Process usernames with multiple clients in parallel (queue + workers)."""
        seen = {r["username"] for r in self.results}
        remaining = [u for u in usernames if u not in seen]
        total = len(usernames)

        if not remaining:
            print("All usernames already processed.")
            self.export_csvs()
            return self.results

        print(f"Processing {len(remaining)} of {total} usernames with {len(clients)} account(s). Delay: {DELAY_SECONDS}s\n")

        queue: asyncio.Queue = asyncio.Queue()
        for u in remaining:
            await queue.put(u)

        workers = [
            self._worker(acc_id, clients[acc_id - 1], queue, total)
            for acc_id in range(1, len(clients) + 1)
        ]
        try:
            await asyncio.gather(*workers, return_exceptions=True)
        except KeyboardInterrupt:
            print("\n[*] Interrupted. Saving progress...")
        finally:
            self.save_progress()
            self.export_csvs()
        return self.results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def main() -> None:
    load_dotenv()
    accounts = load_accounts()
    if not accounts:
        print("Set TELEGRAM_API_ID and TELEGRAM_API_HASH in .env (from https://my.telegram.org)")
        print("For multiple accounts add TELEGRAM_API_ID_2, TELEGRAM_API_HASH_2, etc.")
        sys.exit(1)

    input_path = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT).strip()
    if not os.path.exists(input_path):
        print(f"File not found: {input_path}")
        print(f"Usage: py -3 telegram_username_verifier.py [input.xlsx]")
        sys.exit(1)

    usernames = load_usernames_from_excel(input_path)
    if not usernames:
        print("No valid usernames found in the Excel file.")
        sys.exit(1)
    print(f"Loaded {len(usernames)} usernames from {input_path}")
    print(f"Using {len(accounts)} account(s) (sessions: {SESSION_BASE}, {SESSION_BASE}_2, ...)\n")

    verifier = UsernameVerifier()
    verifier.load_progress()

    clients: list[TelegramClient] = []
    for acc_id, (api_id, api_hash) in enumerate(accounts, 1):
        session_name = SESSION_BASE if acc_id == 1 else f"{SESSION_BASE}_{acc_id}"
        client = TelegramClient(session_name, api_id, api_hash, timeout=30, retry_delay=2)
        await client.start()
        clients.append(client)
        print(f"  Account {acc_id} ready ({session_name})")

    try:
        await verifier.run_multi(clients, usernames)
    finally:
        for c in clients:
            await c.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
