"""
Bulk Telegram Phone Number Checker

Optimized for checking large numbers of phone numbers (10,000+).
Features:
- Reads phone numbers from a file
- Saves progress periodically (resume capability)
- Exports results to CSV/JSON
- Better progress tracking
- Handles rate limits automatically

Usage:
    python telegram_phone_checker_bulk.py
"""

import asyncio
import sys
import json
import csv
import os
import re
from datetime import datetime
from telethon import TelegramClient
from telethon.tl.functions.auth import SendCodeRequest
from telethon.tl import types
from telethon.errors import FloodWaitError, PhoneNumberInvalidError, PhoneNumberBannedError, RPCError


class BulkPhoneChecker:
    """Bulk phone number checker with progress saving."""
    
    def __init__(self, api_id: int, api_hash: str, progress_file: str = "check_progress.json"):
        self.api_id = api_id
        self.api_hash = api_hash
        self.progress_file = progress_file
        self.results = []
        self.processed_count = 0
        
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
    
    def save_progress(self):
        """Save current progress."""
        try:
            with open(self.progress_file, 'w') as f:
                json.dump({
                    'results': self.results,
                    'processed_count': self.processed_count,
                    'last_updated': datetime.now().isoformat()
                }, f, indent=2)
        except Exception as e:
            print(f"Warning: Could not save progress: {e}")
    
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
    
    async def check_phone_number(self, phone_number: str) -> dict:
        """Check a single phone number."""
        client = None
        try:
            client = TelegramClient(None, self.api_id, self.api_hash)
            await client.connect()
            
            try:
                result = await client(SendCodeRequest(
                    phone_number=phone_number,
                    api_id=self.api_id,
                    api_hash=self.api_hash,
                    settings=types.CodeSettings()
                ))
                return {
                    "phone_number": phone_number,
                    "registered": True,
                    "error": None
                }
            except RPCError as e:
                error_message = str(e).lower()
                if "unoccupied" in error_message or "not registered" in error_message:
                    return {
                        "phone_number": phone_number,
                        "registered": False,
                        "error": "Phone number is not registered"
                    }
                raise
                
        except PhoneNumberInvalidError:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is invalid"
            }
        except PhoneNumberBannedError:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is banned"
            }
        except FloodWaitError as e:
            return {
                "phone_number": phone_number,
                "registered": None,
                "error": f"Rate limited. Wait {e.seconds} seconds",
                "wait_time": e.seconds
            }
        except Exception as e:
            error_str = str(e).lower()
            if "phone_number_invalid" in error_str:
                return {
                    "phone_number": phone_number,
                    "registered": False,
                    "error": "Phone number is invalid"
                }
            return {
                "phone_number": phone_number,
                "registered": None,
                "error": f"Error: {str(e)}"
            }
        finally:
            if client:
                await client.disconnect()
    
    async def check_bulk(
        self,
        phone_numbers: list[str],
        delay: float = 2.0,
        save_interval: int = 100,
        max_retries: int = None
    ) -> list[dict]:
        """
        Check multiple phone numbers with progress tracking.
        
        Args:
            phone_numbers: List of phone numbers to check
            delay: Delay between requests in seconds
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
        else:
            print(f"All {total_numbers} numbers already processed!")
            return self.results
        
        print(f"Will save progress every {save_interval} numbers")
        print(f"Estimated time: ~{len(remaining_numbers) * delay / 60:.1f} minutes (without rate limits)\n")
        
        for index, phone in enumerate(remaining_numbers, start=self.processed_count + 1):
            retries = 0
            checked = False
            
            # Progress indicator
            progress_pct = (index / total_numbers) * 100
            elapsed = (datetime.now() - start_time).total_seconds()
            if index > 1:
                avg_time_per_number = elapsed / (index - 1)
                remaining_numbers_count = total_numbers - index + 1
                eta_seconds = avg_time_per_number * remaining_numbers_count
                eta_minutes = eta_seconds / 60
                print(f"[{index}/{total_numbers}] ({progress_pct:.1f}%) ETA: ~{eta_minutes:.1f} min | Checking: {phone}")
            else:
                print(f"[{index}/{total_numbers}] ({progress_pct:.1f}%) | Checking: {phone}")
            
            while not checked:
                result = await self.check_phone_number(phone)
                
                if result.get("wait_time"):
                    wait_time = result["wait_time"]
                    retries += 1
                    
                    if max_retries and retries > max_retries:
                        print(f"  [!] Max retries reached. Skipping.")
                        result["error"] = f"Max retries ({max_retries}) exceeded"
                        self.results.append(result)
                        self.processed_count += 1
                        checked = True
                        continue
                    
                    print(f"  [*] Rate limited. Waiting {wait_time} seconds... (Retry #{retries})")
                    await asyncio.sleep(wait_time)
                    print(f"  [>] Retrying...")
                    continue
                
                self.results.append(result)
                self.processed_count += 1
                checked = True
                
                # Show result
                if result["registered"] is True:
                    print(f"  [+] Registered")
                elif result["registered"] is False:
                    print(f"  [-] Not registered")
                else:
                    print(f"  [?] {result.get('error', 'Unknown')}")
            
            # Save progress periodically
            if index % save_interval == 0:
                self.save_progress()
                print(f"  [*] Progress saved ({index}/{total_numbers} checked)")
            
            # Delay between requests
            if delay > 0 and index < total_numbers:
                await asyncio.sleep(delay)
        
        # Final save
        self.save_progress()
        
        # Calculate statistics
        elapsed_total = (datetime.now() - start_time).total_seconds()
        print(f"\n[*] Completed in {elapsed_total / 60:.1f} minutes")
        print(f"[*] Average: {elapsed_total / total_numbers:.2f} seconds per number")
        
        return self.results


def extract_phone_numbers_from_text(text: str) -> list[str]:
    """Extract phone numbers from text using regex patterns."""
    # Pattern: Match + followed by 10-15 digits, ensuring it's not part of a longer number
    # Use word boundary or end of string to avoid partial matches
    pattern = r'\+\d{10,15}(?=\D|$)'  # + followed by 10-15 digits, followed by non-digit or end
    
    found_numbers = set()
    matches = re.finditer(pattern, text)
    
    for match in matches:
        cleaned = match.group(0)
        # Validate length (international numbers are usually 10-15 digits after +)
        if len(cleaned) >= 11 and len(cleaned) <= 16:
            found_numbers.add(cleaned)
    
    # Remove numbers that are prefixes of other numbers (keep the longer, more complete one)
    numbers_list = sorted(list(found_numbers), key=len, reverse=True)
    filtered_numbers = []
    
    for num in numbers_list:
        # Check if this number is a prefix of any already added number
        is_prefix = False
        for added_num in filtered_numbers:
            # If current number is a prefix of an added number, skip it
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
                
                # Extract text from page
                text = page.extract_text()
                
                if text:
                    # Extract phone numbers from text
                    numbers = extract_phone_numbers_from_text(text)
                    phone_numbers.extend(numbers)
                    print(f"    Found {len(numbers)} phone number(s) on this page")
                
                # Also try extracting from tables
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        for cell in row:
                            if cell:
                                cell_text = str(cell)
                                numbers = extract_phone_numbers_from_text(cell_text)
                                phone_numbers.extend(numbers)
        
        # Remove duplicates and sort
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
    
    # Handle text files
    phone_numbers = []
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):  # Skip empty lines and comments
                    # Also extract phone numbers from each line (in case format varies)
                    numbers = extract_phone_numbers_from_text(line)
                    if numbers:
                        phone_numbers.extend(numbers)
                    else:
                        # If no pattern match, use the line as-is if it looks like a phone number
                        if line.startswith('+') or (line.replace('-', '').replace(' ', '').isdigit()):
                            phone_numbers.append(line)
        return phone_numbers
    except FileNotFoundError:
        print(f"Error: File '{filename}' not found")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading file: {e}")
        sys.exit(1)


async def main():
    """Main function."""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    
    if not api_id or not api_hash:
        print("Error: Please set TELEGRAM_API_ID and TELEGRAM_API_HASH in .env file")
        sys.exit(1)
    
    try:
        api_id = int(api_id)
    except ValueError:
        print("Error: TELEGRAM_API_ID must be a number")
        sys.exit(1)
    
    # Load phone numbers from file or use default
    phone_file = "telegram phone number .pdf"  # Default to PDF
    if len(sys.argv) > 1:
        phone_file = sys.argv[1]
    elif not os.path.exists(phone_file):
        phone_file = "phone_numbers.txt"  # Fallback to text file
    
    if os.path.exists(phone_file):
        print(f"Loading phone numbers from: {phone_file}")
        phone_numbers = load_phone_numbers_from_file(phone_file)
    else:
        print(f"File '{phone_file}' not found.")
        print("\nUsage:")
        print("  python telegram_phone_checker_bulk.py [filename]")
        print("\nSupported formats:")
        print("  - PDF files (.pdf)")
        print("  - Text files (.txt) - one phone number per line")
        print("\nExample:")
        print("  python telegram_phone_checker_bulk.py 'telegram phone number .pdf'")
        sys.exit(1)
    
    print(f"Loaded {len(phone_numbers)} phone numbers\n")
    
    # Initialize checker
    checker = BulkPhoneChecker(api_id, api_hash)
    
    # Load previous progress if exists
    checker.load_progress()
    
    # Check all numbers
    results = await checker.check_bulk(
        phone_numbers,
        delay=2.0,  # 2 second delay between requests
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
