# Quick Start Guide

## Step 1: Install Dependencies

```bash
pip install -r requirements.txt
```

## Step 2: Get Telegram API Credentials

1. Go to https://my.telegram.org
2. Log in with your phone number
3. Go to "API development tools"
4. Fill in the form:
   - App title: Any name (e.g., "Phone Checker")
   - Short name: Any short name
   - Platform: Desktop
   - Description: Optional
5. Click "Create application"
6. Copy your `api_id` (a number) and `api_hash` (a string)

## Step 3: Set Environment Variables

### Windows PowerShell:
```powershell
$env:TELEGRAM_API_ID="12345678"
$env:TELEGRAM_API_HASH="abcdef1234567890abcdef1234567890"
```

### Windows CMD:
```cmd
set TELEGRAM_API_ID=12345678
set TELEGRAM_API_HASH=abcdef1234567890abcdef1234567890
```

### Linux/Mac:
```bash
export TELEGRAM_API_ID=12345678
export TELEGRAM_API_HASH=abcdef1234567890abcdef1234567890
```

## Step 4: Run the Script

### Option 1: Simple Version (Recommended for bulk checking)
```bash
python telegram_phone_checker_simple.py
```

### Option 2: Full Version (Better for single checks)
```bash
python telegram_phone_checker.py
```

## Step 5: Modify Phone Numbers

Edit the script and replace the example phone numbers with your own:

```python
phone_numbers = [
    "+1234567890",  # Replace with actual numbers
    "+0987654321",
]
```

## Expected Output

```
Checking phone numbers...
============================================================

Phone: +1234567890
Status: ✓ Registered
------------------------------------------------------------

Phone: +0987654321
Status: ✗ Not Registered
------------------------------------------------------------
```

## Troubleshooting

**"Rate limited" messages**: 
- This is normal - Telegram enforces rate limits
- The script will automatically wait and retry
- Increase the delay between requests if you see this frequently

**"API credentials invalid"**:
- Double-check your api_id and api_hash
- Make sure environment variables are set correctly
- Restart your terminal after setting environment variables

**"Phone number is invalid"**:
- Ensure phone numbers are in international format: +[country code][number]
- Example: +1234567890 (US), +447911123456 (UK)
