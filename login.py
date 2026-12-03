import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")
import sys
import qrcode
from telethon.sync import TelegramClient
from telethon.errors import SessionPasswordNeededError

# Ensure UTF-8 output on Windows consoles
if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# ============ CONFIG ============
API_ID = int(os.getenv("TELEGRAM_API_ID") or 0)
API_HASH = os.getenv("TELEGRAM_API_HASH", "")
PHONE_NUMBER = os.getenv("TELEGRAM_PHONE", "")

SESSION_FILE = "depot_session"

print("\n=======================================================")
print("  TELEGRAM INSTANT LOGIN (QR Code - No SMS Required!)")
print("=======================================================")

client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
client.connect()

if not client.is_user_authorized():
    print("Generating your login QR code...")
    qr_login = client.qr_login()

    # Save and auto-open QR image for easy scanning
    img = qrcode.make(qr_login.url)
    img_path = os.path.abspath("qr_login.png")
    img.save(img_path)
    try:
        os.startfile(img_path)
    except Exception:
        pass

    print("\n" + "=" * 55)
    print("  HOW TO LOG IN USING YOUR PHONE:")
    print("  1. Open the Telegram app on your phone.")
    print("  2. Go to: Settings  ->  Devices  ->  Link Desktop Device")
    print("  3. Point your camera at the QR image (or scan below):")
    print("=" * 55 + "\n")

    try:
        qr = qrcode.QRCode()
        qr.add_data(qr_login.url)
        qr.print_ascii(invert=True)
    except Exception:
        pass

    print(f"\n(Image also opened in Windows: {img_path})")
    print("\nWaiting for you to scan the QR code on your phone...")

    try:
        qr_login.wait(timeout=120)
    except SessionPasswordNeededError:
        import getpass
        password = getpass.getpass("\nTwo-step verification is enabled. Enter your 2FA password: ")
        client.sign_in(password=password)
    except Exception as e:
        print(f"\n[X] Login timed out or error: {e}")
        client.disconnect()
        sys.exit(1)

me = client.get_me()
print(f"\n[OK] SUCCESS: Telegram login authenticated!")
print(f"Logged in as: {me.first_name} {me.last_name or ''} (@{me.username or 'No Username'}) | Phone: +{me.phone}")

print("\n--- Joined Chats & Groups ---")
dialogs = client.get_dialogs()
for d in dialogs:
    title = d.title or getattr(d, 'name', 'Direct Message / Unnamed')
    if any(k in title.lower() for k in ["sales", "execution", "region", "depot"]):
        print(f"  * Found target group: {title}")

client.disconnect()
print(f"\nSession saved to {SESSION_FILE}.session.")

