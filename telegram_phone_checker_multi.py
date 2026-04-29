"""
Multi-Account Bulk Telegram Phone Number Checker

Optimized for checking large numbers of phone numbers using multiple accounts in parallel.
Uses SendCodeRequest. For accurate results, re-verify with reverify_registered.py (contacts.resolvePhone).

Features:
- Multiple Telegram API accounts running simultaneously
- Reads phone numbers from a file or PDF
- Saves progress periodically (resume capability)
- Exports results to CSV/JSON
- Better progress tracking
- Handles rate limits automatically per account

Usage:
    python telegram_phone_checker_multi.py
"""

import asyncio
import sys
import json
import csv
import os
import re
from datetime import datetime
from typing import List, Tuple, Optional
from telethon import TelegramClient
from telethon.tl.functions.auth import SendCodeRequest
from telethon.tl import types
from telethon.errors import FloodWaitError, PhoneNumberInvalidError, PhoneNumberBannedError, RPCError


class MultiAccountPhoneChecker:
    """Multi-account bulk phone number checker with parallel processing."""
    
    def __init__(self, accounts: List[Tuple[int, str]], progress_file: str = "check_progress.json"):
        """
        Initialize with multiple API accounts.
        
        Args:
            accounts: List of tuples (api_id, api_hash) for each account
            progress_file: File to save progress
        """
        self.accounts = accounts
        self.num_accounts = len(accounts)
        self.progress_file = progress_file
        self.results = []
        self.processed_count = 0
        self.lock = asyncio.Lock()  # For thread-safe result updates
        
    def load_progress(self):
        """Load previous progress if exists."""
        if os.path.exists(self.progress_file):
            try:
                with open(self.progress_file, 'r') as f:
                    data = json.load(f)
                    self.results = data.get('results', [])
                    self.processed_count = data.get('processed_count', 0)
                    print(f"Loaded previous progress: {self.processed_count} numbers already checked")
                    return True
            except Exception as e:
                print(f"Warning: Could not load progress file: {e}")
        return False
    
    async def save_progress(self, acquire_lock: bool = True):
        """Save current progress (thread-safe)."""
        async def _do_save():
            try:
                with open(self.progress_file, 'w') as f:
                    json.dump({
                        'results': self.results,
                        'processed_count': self.processed_count,
                        'last_updated': datetime.now().isoformat()
                    }, f, indent=2)
            except Exception as e:
                print(f"Warning: Could not save progress: {e}")
        
        if acquire_lock:
            async with self.lock:
                await _do_save()
        else:
            # Already holding the lock, save directly
            await _do_save()
    
    def export_results(self, output_file: str = None, format: str = 'csv'):
        """Export results to file."""
        if output_file is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_file = f"phone_check_results_{timestamp}.{format}"
        
        if format == 'csv':
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['Phone Number', 'Registered', 'Status', 'Error'])
                for result in self.results:
                    status = "Registered" if result["registered"] else "Not Registered"
                    if result["registered"] is None:
                        status = "Unknown"
                    writer.writerow([
                        result["phone_number"],
                        result["registered"],
                        status,
                        result.get("error", "")
                    ])
        elif format == 'json':
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(self.results, f, indent=2, ensure_ascii=False)
        
        print(f"\nResults exported to: {output_file}")
        return output_file
    
    async def check_phone_number(self, api_id: int, api_hash: str, phone_number: str, account_id: int) -> dict:
        """Check a single phone number using a specific account."""
        client = None
        try:
            # Add timeout for connection
            client = TelegramClient(None, api_id, api_hash, timeout=30, retry_delay=2)
            
            # Connect with timeout
            try:
                await asyncio.wait_for(client.connect(), timeout=30)
            except asyncio.TimeoutError:
                return {
                    "phone_number": phone_number,
                    "registered": None,
                    "error": "Connection timeout",
                    "account_used": account_id
                }
            
            # SendCodeRequest - may have false positives; use reverify_registered.py for accuracy
            try:
                result = await asyncio.wait_for(
                    client(SendCodeRequest(
                        phone_number=phone_number,
                        api_id=api_id,
                        api_hash=api_hash,
                        settings=types.CodeSettings()
                    )),
                    timeout=30
                )
                return {
                    "phone_number": phone_number,
                    "registered": True,
                    "error": None,
                    "account_used": account_id
                }
            except asyncio.TimeoutError:
                return {
                    "phone_number": phone_number,
                    "registered": None,
                    "error": "Request timeout",
                    "account_used": account_id
                }
            except RPCError as e:
                error_message = str(e).lower()
                if "unoccupied" in error_message or "not registered" in error_message:
                    return {
                        "phone_number": phone_number,
                        "registered": False,
                        "error": "Phone number is not registered",
                        "account_used": account_id
                    }
                raise

        except PhoneNumberInvalidError:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is invalid",
                "account_used": account_id
            }
        except PhoneNumberBannedError:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is banned",
                "account_used": account_id
            }
        except FloodWaitError as e:
            return {
                "phone_number": phone_number,
                "registered": None,
                "error": f"Rate limited. Wait {e.seconds} seconds",
                "wait_time": e.seconds,
                "account_used": account_id
            }
        except Exception as e:
            error_str = str(e).lower()
            if "phone_number_invalid" in error_str:
                return {
                    "phone_number": phone_number,
                    "registered": False,
                    "error": "Phone number is invalid",
                    "account_used": account_id
                }
            # Check for connection/auth errors
            if "auth" in error_str or "connection" in error_str or "timeout" in error_str:
                return {
                    "phone_number": phone_number,
                    "registered": None,
                    "error": f"Connection/Auth error: {str(e)[:100]}",
                    "account_used": account_id
                }
            return {
                "phone_number": phone_number,
                "registered": None,
                "error": f"Error: {str(e)[:100]}",
                "account_used": account_id
            }
        finally:
            if client:
                try:
                    await asyncio.wait_for(client.disconnect(), timeout=5)
                except:
                    pass  # Ignore disconnect errors
    
    async def worker(self, account_id: int, api_id: int, api_hash: str, queue: asyncio.Queue, 
                    total_numbers: int, delay: float, save_interval: int):
        """Worker coroutine that processes phone numbers from the queue."""
        processed = 0
        consecutive_errors = 0
        max_consecutive_errors = 10  # Stop worker after 10 consecutive errors
        last_activity_time = datetime.now()
        
        while True:
            try:
                # Get next phone number from queue (with timeout)
                phone_number = await asyncio.wait_for(queue.get(), timeout=5.0)
            except asyncio.TimeoutError:
                # Check if queue is really empty or just waiting
                if queue.empty():
                    # Queue is empty, worker is done
                    break
                else:
                    # Queue has items but timeout occurred, continue trying
                    print(f"  [Account {account_id}] Timeout waiting for queue, but queue not empty. Retrying...")
                    continue
            
            if phone_number is None:  # Sentinel value to stop worker
                break
            
            retries = 0
            checked = False
            max_retries_per_number = 5  # Limit retries per number
            
            while not checked and retries < max_retries_per_number:
                result = await self.check_phone_number(api_id, api_hash, phone_number, account_id)
                
                if result.get("wait_time"):
                    wait_time = result["wait_time"]
                    retries += 1
                    print(f"  [Account {account_id}] Rate limited. Waiting {wait_time}s... (Retry #{retries})")
                    await asyncio.sleep(wait_time)
                    consecutive_errors = 0  # Reset on successful retry
                    continue
                
                # Check if there was an error
                if result["registered"] is None and result.get("error"):
                    error_msg = result.get("error", "").lower()
                    # If it's a connection/auth error, count it
                    if "timeout" in error_msg or "connection" in error_msg or "auth" in error_msg:
                        consecutive_errors += 1
                        retries += 1
                        if consecutive_errors >= max_consecutive_errors:
                            print(f"  [!] [Account {account_id}] Too many consecutive errors ({consecutive_errors}). Pausing worker for 60s, then retrying...")
                            # Don't stop worker, just pause and reset error count
                            await asyncio.sleep(60)
                            consecutive_errors = 0
                            retries = 0
                            # Put the number back in queue and try next one
                            await queue.put(phone_number)
                            queue.task_done()
                            break  # Break inner loop, continue with next number
                        if retries < max_retries_per_number:
                            wait_time = min(5 * retries, 30)  # Exponential backoff, max 30s
                            print(f"  [Account {account_id}] Error: {result.get('error')}. Retrying in {wait_time}s... (Retry #{retries})")
                            await asyncio.sleep(wait_time)
                            continue
                
                # Successfully checked (or max retries reached)
                should_save = False
                current_count = 0
                
                async with self.lock:
                    self.results.append(result)
                    self.processed_count += 1
                    processed += 1
                    current_count = self.processed_count
                    last_activity_time = datetime.now()
                    
                    # Check if we should save (but do it outside the lock)
                    if current_count % save_interval == 0:
                        should_save = True
                    elif current_count % 50 == 0:
                        should_save = True
                
                # Show result (outside lock to avoid blocking)
                if result["registered"] is True:
                    print(f"[Account {account_id}] [{current_count}/{total_numbers}] {phone_number} [+] Registered")
                elif result["registered"] is False:
                    print(f"[Account {account_id}] [{current_count}/{total_numbers}] {phone_number} [-] Not registered")
                else:
                    print(f"[Account {account_id}] [{current_count}/{total_numbers}] {phone_number} [?] {result.get('error', 'Unknown')}")
                
                # Save progress outside the lock (like bulk version)
                if should_save:
                    await self.save_progress()
                    if current_count % save_interval == 0:
                        print(f"  [*] Progress saved ({current_count}/{total_numbers} checked)")
                
                consecutive_errors = 0  # Reset on success
                checked = True
            
            if not checked:
                # Max retries reached, mark as error and continue
                async with self.lock:
                    result = {
                        "phone_number": phone_number,
                        "registered": None,
                        "error": f"Max retries ({max_retries_per_number}) exceeded",
                        "account_used": account_id
                    }
                    self.results.append(result)
                    self.processed_count += 1
                    print(f"[Account {account_id}] [{self.processed_count}/{total_numbers}] {phone_number} [!] Max retries exceeded")
            
            # Delay between requests
            if delay > 0:
                await asyncio.sleep(delay)
            
            queue.task_done()
        
        # Save progress when worker finishes (need to acquire lock here)
        await self.save_progress(acquire_lock=True)
        print(f"[Account {account_id}] Worker finished. Processed {processed} numbers.")
    
    async def check_bulk(
        self,
        phone_numbers: list[str],
        delay: float = 2.0,
        save_interval: int = 100,
        max_retries: int = None
    ) -> list[dict]:
        """
        Check multiple phone numbers using multiple accounts in parallel.
        
        Args:
            phone_numbers: List of phone numbers to check
            delay: Delay between requests in seconds per account
            save_interval: Save progress every N numbers
            max_retries: Maximum retries per number (None = unlimited)
        """
        total_numbers = len(phone_numbers)
        start_time = datetime.now()
        
        # Skip already processed numbers
        processed_numbers = {r["phone_number"] for r in self.results}
        remaining_numbers = [p for p in phone_numbers if p not in processed_numbers]
        
        if remaining_numbers:
            print(f"Processing {len(remaining_numbers)} remaining numbers (out of {total_numbers} total)")
            print(f"Using {self.num_accounts} account(s) in parallel")
        else:
            print(f"All {total_numbers} numbers already processed!")
            return self.results
        
        print(f"Will save progress every {save_interval} numbers")
        estimated_time = len(remaining_numbers) * delay / self.num_accounts / 60
        print(f"Estimated time: ~{estimated_time:.1f} minutes (without rate limits)\n")
        
        # Create queue and add all phone numbers
        queue = asyncio.Queue()
        for phone in remaining_numbers:
            await queue.put(phone)
        
        # Create worker tasks for each account
        workers = []
        for account_id, (api_id, api_hash) in enumerate(self.accounts, 1):
            worker_task = self.worker(account_id, api_id, api_hash, queue, total_numbers, delay, save_interval)
            workers.append(worker_task)
        
        try:
            # Run all workers concurrently
            await asyncio.gather(*workers, return_exceptions=True)
        except KeyboardInterrupt:
            print("\n[*] Interrupted by user. Saving progress...")
        except Exception as e:
            print(f"\n[!] Error occurred: {e}. Saving progress...")
        finally:
            # Always save progress when stopping
            await self.save_progress()
            print(f"[*] Final progress saved. Checked {self.processed_count}/{total_numbers} numbers.")
        
        # Calculate statistics
        elapsed_total = (datetime.now() - start_time).total_seconds()
        print(f"\n[*] Completed in {elapsed_total / 60:.1f} minutes")
        print(f"[*] Average: {elapsed_total / len(remaining_numbers):.2f} seconds per number")
        print(f"[*] Speedup: ~{self.num_accounts}x faster with {self.num_accounts} accounts")
        
        return self.results


def extract_phone_numbers_from_text(text: str) -> list[str]:
    """Extract phone numbers from text using regex patterns."""
    pattern = r'\+\d{10,15}(?=\D|$)'
    
    found_numbers = set()
    matches = re.finditer(pattern, text)
    
    for match in matches:
        cleaned = match.group(0)
        if len(cleaned) >= 11 and len(cleaned) <= 16:
            found_numbers.add(cleaned)
    
    # Remove numbers that are prefixes of other numbers
    numbers_list = sorted(list(found_numbers), key=len, reverse=True)
    filtered_numbers = []
    
    for num in numbers_list:
        is_prefix = False
        for added_num in filtered_numbers:
            if added_num.startswith(num) and len(added_num) > len(num):
                is_prefix = True
                break
        if not is_prefix:
            filtered_numbers.append(num)
    
    return sorted(filtered_numbers)


def load_phone_numbers_from_pdf(filename: str) -> list[str]:
    """Extract phone numbers from a PDF file."""
    try:
        import pdfplumber
        
        print(f"Reading PDF: {filename}")
        phone_numbers = []
        
        with pdfplumber.open(filename) as pdf:
            print(f"PDF has {len(pdf.pages)} page(s)")
            
            for page_num, page in enumerate(pdf.pages, 1):
                print(f"  Processing page {page_num}/{len(pdf.pages)}...")
                
                text = page.extract_text()
                if text:
                    numbers = extract_phone_numbers_from_text(text)
                    phone_numbers.extend(numbers)
                    print(f"    Found {len(numbers)} phone number(s) on this page")
                
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        for cell in row:
                            if cell:
                                cell_text = str(cell)
                                numbers = extract_phone_numbers_from_text(cell_text)
                                phone_numbers.extend(numbers)
        
        unique_numbers = sorted(list(set(phone_numbers)))
        print(f"\nTotal unique phone numbers found: {len(unique_numbers)}")
        
        return unique_numbers
        
    except ImportError:
        print("Error: pdfplumber is not installed. Install it with: pip install pdfplumber")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading PDF: {e}")
        sys.exit(1)


def load_phone_numbers_from_file(filename: str) -> list[str]:
    """Load phone numbers from a text file or PDF file."""
    if filename.lower().endswith('.pdf'):
        return load_phone_numbers_from_pdf(filename)
    
    phone_numbers = []
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    numbers = extract_phone_numbers_from_text(line)
                    if numbers:
                        phone_numbers.extend(numbers)
                    else:
                        if line.startswith('+') or (line.replace('-', '').replace(' ', '').isdigit()):
                            phone_numbers.append(line)
        return phone_numbers
    except FileNotFoundError:
        print(f"Error: File '{filename}' not found")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading file: {e}")
        sys.exit(1)


def load_accounts_from_env() -> List[Tuple[int, str]]:
    """Load multiple API accounts from environment variables."""
    accounts = []
    
    # Check for single account format first (this is account 1)
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    
    if api_id and api_hash:
        try:
            accounts.append((int(api_id), api_hash))
        except ValueError:
            print("Error: TELEGRAM_API_ID must be a number")
            sys.exit(1)
    
    # Check for numbered accounts starting from _1 (if single format doesn't exist)
    # or from _2 (if single format exists)
    start_index = 2 if (api_id and api_hash) else 1
    
    account_index = start_index
    while True:
        api_id_key = f"TELEGRAM_API_ID_{account_index}"
        api_hash_key = f"TELEGRAM_API_HASH_{account_index}"
        
        api_id = os.getenv(api_id_key)
        api_hash = os.getenv(api_hash_key)
        
        if not api_id or not api_hash:
            break
        
        try:
            accounts.append((int(api_id), api_hash))
            account_index += 1
        except ValueError:
            print(f"Error: {api_id_key} must be a number")
            sys.exit(1)
    
    if not accounts:
        print("Error: No API credentials found!")
        print("\nSet credentials in .env file:")
        print("  Option 1 (Single account):")
        print("    TELEGRAM_API_ID=your_api_id")
        print("    TELEGRAM_API_HASH=your_api_hash")
        print("\n  Option 2 (Multiple accounts - numbered from _1):")
        print("    TELEGRAM_API_ID_1=your_api_id_1")
        print("    TELEGRAM_API_HASH_1=your_api_hash_1")
        print("    TELEGRAM_API_ID_2=your_api_id_2")
        print("    TELEGRAM_API_HASH_2=your_api_hash_2")
        print("    # ... add more accounts as needed")
        print("\n  Option 3 (Mixed - single + numbered from _2):")
        print("    TELEGRAM_API_ID=your_api_id_1")
        print("    TELEGRAM_API_HASH=your_api_hash_1")
        print("    TELEGRAM_API_ID_2=your_api_id_2")
        print("    TELEGRAM_API_HASH_2=your_api_hash_2")
        print("    # ... add more accounts as needed")
        sys.exit(1)
    
    return accounts


async def main():
    """Main function."""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    # Load multiple accounts
    accounts = load_accounts_from_env()
    print(f"Loaded {len(accounts)} account(s)\n")
    
    # Load phone numbers from file or use default
    phone_file = "telegram phone number .pdf"
    if len(sys.argv) > 1:
        phone_file = sys.argv[1]
    elif not os.path.exists(phone_file):
        phone_file = "phone_numbers.txt"
    
    if os.path.exists(phone_file):
        print(f"Loading phone numbers from: {phone_file}")
        phone_numbers = load_phone_numbers_from_file(phone_file)
    else:
        print(f"File '{phone_file}' not found.")
        print("\nUsage:")
        print("  python telegram_phone_checker_multi.py [filename]")
        sys.exit(1)
    
    print(f"Loaded {len(phone_numbers)} phone numbers\n")
    
    # Initialize checker
    checker = MultiAccountPhoneChecker(accounts)
    
    # Load previous progress if exists
    checker.load_progress()
    
    # Check all numbers
    results = await checker.check_bulk(
        phone_numbers,
        delay=2.0,  # 2 second delay between requests per account
        save_interval=100,  # Save every 100 numbers
        max_retries=None  # Unlimited retries
    )
    
    # Print summary
    print("\n" + "=" * 60)
    print("FINAL SUMMARY")
    print("=" * 60)
    
    registered_count = sum(1 for r in results if r["registered"] is True)
    not_registered_count = sum(1 for r in results if r["registered"] is False)
    error_count = sum(1 for r in results if r["registered"] is None)
    
    print(f"Total checked: {len(results)}")
    print(f"[+] Registered: {registered_count} ({registered_count/len(results)*100:.1f}%)")
    print(f"[-] Not registered: {not_registered_count} ({not_registered_count/len(results)*100:.1f}%)")
    print(f"[?] Errors/Unknown: {error_count} ({error_count/len(results)*100:.1f}%)")
    print("=" * 60)
    
    # Export results
    print("\nExporting results...")
    csv_file = checker.export_results(format='csv')
    json_file = checker.export_results(format='json')
    
    print(f"\nDone! Check {csv_file} for results.")


if __name__ == "__main__":
    asyncio.run(main())
