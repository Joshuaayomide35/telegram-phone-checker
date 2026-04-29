"""
Telegram Phone Number Verification Script

This script uses Telethon library to check if a phone number is registered.

IMPORTANT: This script will CONTINUOUSLY RETRY on rate limits until all
phone numbers are checked. When Telegram returns a FLOOD_WAIT error, the
script automatically waits the required time and retries. It will keep
doing this until every number is successfully checked (or max_retries is
reached if specified).

Requirements:
- Telegram API credentials (api_id and api_hash) from https://my.telegram.org
- Python packages: telethon, asyncio, python-dotenv

Usage:
    python telegram_phone_checker.py
"""

import asyncio
import sys
from typing import Optional
from telethon import TelegramClient
from telethon.tl.functions.auth import CheckPhoneRequest
from telethon.errors import FloodWaitError, PhoneNumberInvalidError, PhoneNumberBannedError


class TelegramPhoneChecker:
    """
    A class to check if phone numbers are registered on Telegram.
    
    This uses Telegram's official auth.checkPhone method which requires
    API credentials but doesn't require full authentication.
    """
    
    def __init__(self, api_id: int, api_hash: str):
        """
        Initialize the checker with Telegram API credentials.
        
        Args:
            api_id: Your Telegram API ID (get from https://my.telegram.org)
            api_hash: Your Telegram API hash
        """
        self.api_id = api_id
        self.api_hash = api_hash
        self.client: Optional[TelegramClient] = None
    
    async def __aenter__(self):
        """Async context manager entry."""
        self.client = TelegramClient(
            "phone_checker_session",
            self.api_id,
            self.api_hash
        )
        await self.client.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if self.client:
            await self.client.disconnect()
    
    async def check_phone(self, phone_number: str) -> dict:
        """
        Check if a phone number is registered on Telegram.
        
        Args:
            phone_number: Phone number in international format (e.g., +1234567890)
        
        Returns:
            dict with keys:
                - registered: bool (True if number is registered)
                - error: str (error message if any)
                - details: dict (additional info from Telegram)
        """
        try:
            # Use Telegram's auth.checkPhone method via Telethon
            result = await self.client(CheckPhoneRequest(phone=phone_number))
            
            # The result contains phone_registered field
            return {
                "registered": result.phone_registered if hasattr(result, 'phone_registered') else True,
                "error": None,
                "details": {
                    "phone_number": phone_number,
                    "phone_registered": getattr(result, 'phone_registered', None),
                }
            }
            
        except PhoneNumberInvalidError:
            return {
                "registered": False,
                "error": "Phone number is invalid",
                "details": {"phone_number": phone_number}
            }
        except PhoneNumberBannedError:
            return {
                "registered": False,
                "error": "Phone number is banned",
                "details": {"phone_number": phone_number}
            }
        except FloodWaitError as e:
            wait_time = e.seconds
            return {
                "registered": None,
                "error": f"Rate limited. Wait {wait_time} seconds",
                "wait_time": wait_time,
                "details": {"phone_number": phone_number}
            }
        except Exception as e:
            return {
                "registered": None,
                "error": f"Error: {str(e)}",
                "details": {"phone_number": phone_number}
            }
    
    async def check_phones(
        self, 
        phone_numbers: list[str], 
        delay: float = 1.0,
        max_retries: int = None  # None = unlimited retries, will keep retrying until done
    ) -> list[dict]:
        """
        Check multiple phone numbers with automatic rate limit handling.
        Will continuously retry with wait times until all numbers are checked.
        
        Args:
            phone_numbers: List of phone numbers to check
            delay: Delay between requests in seconds (default: 1.0)
            max_retries: Maximum retries per number (None = unlimited, will keep retrying)
        
        Returns:
            List of result dictionaries
        """
        results = []
        total_numbers = len(phone_numbers)
        
        print(f"Starting to check {total_numbers} phone number(s)...")
        print("Will automatically retry on rate limits until all numbers are checked.\n")
        
        for index, phone in enumerate(phone_numbers, 1):
            retries = 0
            checked = False
            
            print(f"[{index}/{total_numbers}] Checking: {phone}")
            
            while not checked:
                result = await self.check_phone(phone)
                
                # If rate limited, wait and retry indefinitely
                if result.get("wait_time"):
                    wait_time = result["wait_time"]
                    retries += 1
                    
                    if max_retries and retries > max_retries:
                        print(f"  ⚠ Max retries reached for {phone}. Skipping.")
                        result["error"] = f"Max retries ({max_retries}) exceeded"
                        results.append(result)
                        checked = True
                        continue
                    
                    print(f"  ⏳ Rate limited. Waiting {wait_time} seconds... (Retry #{retries})")
                    await asyncio.sleep(wait_time)
                    print(f"  ↻ Retrying {phone}...")
                    continue
                
                # Successfully checked (or got a definitive error)
                results.append(result)
                checked = True
                
                # Show result
                if result["registered"] is True:
                    print(f"  ✓ Registered on Telegram")
                elif result["registered"] is False:
                    print(f"  ✗ Not registered on Telegram")
                else:
                    print(f"  ? Status unknown: {result.get('error', 'Unknown error')}")
            
            # Add delay between requests to avoid rate limits
            if delay > 0 and index < total_numbers:  # Don't delay after last number
                await asyncio.sleep(delay)
            
            print()  # Empty line for readability
        
        return results


async def main():
    """
    Main function to run the phone checker.
    
    You need to:
    1. Get API credentials from https://my.telegram.org
    2. Set them in .env file or as environment variables
    """
    import os
    from dotenv import load_dotenv
    
    # Load environment variables from .env file
    load_dotenv()
    
    # Get API credentials from environment or set them here
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    
    if not api_id or not api_hash:
        print("Error: Please set TELEGRAM_API_ID and TELEGRAM_API_HASH environment variables")
        print("\nTo get your API credentials:")
        print("1. Go to https://my.telegram.org")
        print("2. Log in with your phone number")
        print("3. Go to 'API development tools'")
        print("4. Create an application and copy api_id and api_hash")
        print("\nThen either:")
        print("  1. Set them in the .env file (recommended)")
        print("  2. Set them as environment variables:")
        print("     export TELEGRAM_API_ID=your_api_id")
        print("     export TELEGRAM_API_HASH=your_api_hash")
        sys.exit(1)
    
    try:
        api_id = int(api_id)
    except ValueError:
        print("Error: TELEGRAM_API_ID must be a number")
        sys.exit(1)
    
    # Example usage
    phone_numbers = [
        "+2347031090186",  # Replace with actual phone numbers
        # Add more phone numbers here
    ]
    
    async with TelegramPhoneChecker(api_id, api_hash) as checker:
        results = await checker.check_phones(
            phone_numbers,
            delay=1.0,  # 1 second delay between requests
            max_retries=None  # None = unlimited retries, will keep going until done
        )
        
        # Print summary
        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        
        registered_count = sum(1 for r in results if r["registered"] is True)
        not_registered_count = sum(1 for r in results if r["registered"] is False)
        error_count = sum(1 for r in results if r["registered"] is None)
        
        print(f"Total checked: {len(results)}")
        print(f"✓ Registered: {registered_count}")
        print(f"✗ Not registered: {not_registered_count}")
        print(f"? Errors/Unknown: {error_count}")
        print("=" * 60)
        
        # Detailed results
        print("\nDetailed Results:")
        print("-" * 60)
        for result in results:
            status = "✓ Registered" if result["registered"] else "✗ Not Registered"
            if result["registered"] is None:
                status = "? Unknown/Error"
            
            print(f"Phone: {result['details']['phone_number']}")
            print(f"Status: {status}")
            if result.get("error") and result["registered"] is not False:
                print(f"Info: {result['error']}")
            print("-" * 60)


if __name__ == "__main__":
    asyncio.run(main())
