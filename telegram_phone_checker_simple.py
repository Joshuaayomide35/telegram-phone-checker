"""
Simplified Telegram Phone Number Checker

This version uses Telethon library with a custom CheckPhone request.

IMPORTANT: This script will CONTINUOUSLY RETRY on rate limits until all
phone numbers are checked. When Telegram returns a FLOOD_WAIT error, the
script automatically waits the required time and retries. It will keep
doing this until every number is successfully checked (or max_retries is
reached if specified).

Note: Still subject to Telegram's rate limits, but this approach
may be more efficient for bulk checking.
"""

import asyncio
import sys
from telethon import TelegramClient
from telethon.tl.functions.auth import SendCodeRequest
from telethon.tl import types
from telethon.errors import FloodWaitError, PhoneNumberInvalidError, PhoneNumberBannedError, RPCError


async def check_phone_number(api_id: int, api_hash: str, phone_number: str) -> dict:
    """
    Check if a single phone number is registered on Telegram.
    
    NOTE: This uses SendCodeRequest as a workaround. If the number is registered,
    Telegram will attempt to send a verification code. The error handling catches
    cases where the number is not registered before any SMS is actually sent.
    
    This creates a minimal client connection, checks the number, and disconnects.
    This approach may help reduce rate limiting compared to maintaining a session.
    
    Args:
        api_id: Your Telegram API ID
        api_hash: Your Telegram API hash
        phone_number: Phone number in international format (e.g., +1234567890)
    
    Returns:
        dict with registration status and error information
    """
    client = None
    try:
        # Create a minimal client without session persistence
        client = TelegramClient(
            None,  # No session file
            api_id,
            api_hash
        )
        
        await client.connect()
        
        # Use SendCodeRequest as a workaround - if it succeeds, number is registered
        # If number is not registered, it will raise an error
        try:
            result = await client(SendCodeRequest(
                phone_number=phone_number,
                api_id=api_id,
                api_hash=api_hash,
                settings=types.CodeSettings()  # Empty CodeSettings
            ))
            # If we get here without error, the number is registered
            return {
                "phone_number": phone_number,
                "registered": True,
                "error": None
            }
        except RPCError as e:
            error_code = e.code if hasattr(e, 'code') else None
            error_message = str(e).lower()
            
            # Check for specific error codes/messages that indicate not registered
            if error_code == 400 and ("unoccupied" in error_message or "not registered" in error_message):
                return {
                    "phone_number": phone_number,
                    "registered": False,
                    "error": "Phone number is not registered"
                }
            # Re-raise other RPC errors to be handled below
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
        # Check error message for clues
        error_str = str(e).lower()
        if "phone_number_invalid" in error_str:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is invalid"
            }
        elif "phone_number_banned" in error_str:
            return {
                "phone_number": phone_number,
                "registered": False,
                "error": "Phone number is banned"
            }
        return {
            "phone_number": phone_number,
            "registered": None,
            "error": f"Error: {str(e)}"
        }
    finally:
        if client:
            await client.disconnect()


async def check_multiple_phones(
    api_id: int,
    api_hash: str,
    phone_numbers: list[str],
    delay: float = 2.0,
    max_retries: int = None  # None = unlimited retries
) -> list[dict]:
    """
    Check multiple phone numbers with automatic rate limit handling.
    Will continuously retry with wait times until all numbers are checked.
    
    Args:
        api_id: Your Telegram API ID
        api_hash: Your Telegram API hash
        phone_numbers: List of phone numbers to check
        delay: Delay between requests in seconds (default: 2.0)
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
            result = await check_phone_number(api_id, api_hash, phone)
            
            # If rate limited, wait and retry indefinitely
            if result.get("wait_time"):
                wait_time = result["wait_time"]
                retries += 1
                
                if max_retries and retries > max_retries:
                    print(f"  [!] Max retries reached for {phone}. Skipping.")
                    result["error"] = f"Max retries ({max_retries}) exceeded"
                    results.append(result)
                    checked = True
                    continue
                
                print(f"  [*] Rate limited. Waiting {wait_time} seconds... (Retry #{retries})")
                await asyncio.sleep(wait_time)
                print(f"  [>] Retrying {phone}...")
                continue
            
            # Successfully checked (or got a definitive error)
            results.append(result)
            checked = True
            
            # Show result
            if result["registered"] is True:
                print(f"  [+] Registered on Telegram")
            elif result["registered"] is False:
                print(f"  [-] Not registered on Telegram")
            else:
                print(f"  [?] Status unknown: {result.get('error', 'Unknown error')}")
        
        # Delay between requests to minimize rate limiting
        if delay > 0 and index < total_numbers:  # Don't delay after last number
            await asyncio.sleep(delay)
        
        print()  # Empty line for readability
    
    return results


async def main():
    """Main function with example usage."""
    import os
    from dotenv import load_dotenv
    
    # Load environment variables from .env file
    load_dotenv()
    
    # Get API credentials
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    
    if not api_id or not api_hash:
        print("Error: Please set TELEGRAM_API_ID and TELEGRAM_API_HASH")
        print("\nGet credentials from: https://my.telegram.org")
        sys.exit(1)
    
    try:
        api_id = int(api_id)
    except ValueError:
        print("Error: TELEGRAM_API_ID must be a number")
        sys.exit(1)
    
    # Phone numbers to check
    phone_numbers = [
        "+1234567890",
    ]
    
    print("Checking phone numbers...")
    print("=" * 60)
    
    results = await check_multiple_phones(
        api_id,
        api_hash,
        phone_numbers,
        delay=2.0,  # 2 second delay between requests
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
    print(f"[+] Registered: {registered_count}")
    print(f"[-] Not registered: {not_registered_count}")
    print(f"[?] Errors/Unknown: {error_count}")
    print("=" * 60)
    
    # Detailed results
    print("\nDetailed Results:")
    print("-" * 60)
    for result in results:
        status = "[+] Registered" if result["registered"] else "[-] Not Registered"
        if result["registered"] is None:
            status = "[?] Unknown/Error"
        
        print(f"Phone: {result['phone_number']}")
        print(f"Status: {status}")
        if result.get("error") and result["registered"] is not False:
            print(f"Info: {result['error']}")
        print("-" * 60)


if __name__ == "__main__":
    asyncio.run(main())
