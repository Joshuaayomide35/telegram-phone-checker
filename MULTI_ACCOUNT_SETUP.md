# Multi-Account Setup Guide

This guide explains how to use multiple Telegram API accounts for faster phone number checking.

## Benefits

- **Faster Processing**: With N accounts, you can check numbers N times faster (in theory)
- **Better Rate Limit Handling**: Each account has its own rate limit, so you can process more numbers simultaneously
- **Parallel Processing**: Multiple accounts work simultaneously on different numbers

## Setup

### Step 1: Get Multiple API Credentials

1. Go to https://my.telegram.org
2. Log in with different phone numbers/accounts
3. For each account, go to "API development tools"
4. Create an application and copy `api_id` and `api_hash`

### Step 2: Configure .env File

Edit your `.env` file and add multiple accounts:

```env
# Account 1
TELEGRAM_API_ID_1=39784977
TELEGRAM_API_HASH_1=6044160aa2ab53be42ccee462489d295

# Account 2
TELEGRAM_API_ID_2=12345678
TELEGRAM_API_HASH_2=abcdef1234567890abcdef1234567890

# Account 3
TELEGRAM_API_ID_3=87654321
TELEGRAM_API_HASH_3=fedcba0987654321fedcba0987654321

# Add more accounts as needed...
```

**Note**: You can also keep the single account format for backward compatibility:
```env
TELEGRAM_API_ID=39784977
TELEGRAM_API_HASH=6044160aa2ab53be42ccee462489d295
```

### Step 3: Run the Multi-Account Script

```bash
python telegram_phone_checker_multi.py
```

Or specify a file:
```bash
python telegram_phone_checker_multi.py "telegram phone number .pdf"
```

## How It Works

1. **Queue System**: All phone numbers are put into a queue
2. **Worker Pool**: Each account runs as a separate worker
3. **Parallel Processing**: Workers pull numbers from the queue and process them simultaneously
4. **Rate Limiting**: Each account handles its own rate limits independently
5. **Progress Saving**: Results are aggregated and saved periodically

## Performance

- **1 account**: ~2 seconds per number = ~5.5 hours for 10,000 numbers
- **5 accounts**: ~0.4 seconds per number = ~1.1 hours for 10,000 numbers (theoretical)
- **10 accounts**: ~0.2 seconds per number = ~33 minutes for 10,000 numbers (theoretical)

**Note**: Actual speed depends on Telegram's rate limits. More accounts = faster, but each account still has rate limits.

## Important Notes

1. **Rate Limits**: Each account has its own rate limit. More accounts = more total throughput
2. **Account Limits**: Telegram may limit how many API applications you can create per account
3. **Legal**: Only use accounts you own or have permission to use
4. **Progress**: Progress is saved and can be resumed if interrupted

## Troubleshooting

**"No API credentials found"**
- Make sure your `.env` file has at least one account configured
- Check that account numbers start from `_1` (not `_0`)

**"Rate limited"**
- This is normal - each account handles its own rate limits
- The script will automatically wait and retry

**"Account X Worker finished"**
- This means that account finished processing its share
- Other accounts continue until the queue is empty

## Example Output

```
Loaded 3 account(s)

Processing 10000 remaining numbers (out of 10000 total)
Using 3 account(s) in parallel
Will save progress every 100 numbers
Estimated time: ~111.1 minutes (without rate limits)

[Account 1] [1/10000] +1234567890 [+] Registered
[Account 2] [2/10000] +2345678901 [-] Not registered
[Account 3] [3/10000] +3456789012 [+] Registered
...
```
