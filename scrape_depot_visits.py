"""
Depot Visit Scraper — Sales Execution Region 1-6 Telegram groups
==================================================================

Extracts: Date, Group, Salesman, Depot, Contact, Latitude, Longitude
from daily depot-visit photo posts + location pins, and produces a
timestamped Excel file in output/ folder with:
  - Sheet 1 "Visits"           -> one row per depot visit with GPS coordinates
  - Sheet 2 "Daily Summary"    -> count of total visits per day
  - Sheet 3 "Daily by Salesman" -> count of visits per group/salesman per day
"""

import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")
import re
import time
from datetime import datetime, timedelta
from collections import defaultdict

import pandas as pd
from telethon.sync import TelegramClient
from telethon.tl.types import MessageMediaPhoto, MessageMediaGeo, MessageMediaVenue, MessageMediaGeoLive, User

# ============ CONFIG ============

API_ID = int(os.getenv("TELEGRAM_API_ID") or 0)
API_HASH = os.getenv("TELEGRAM_API_HASH", "")
PHONE_NUMBER = os.getenv("TELEGRAM_PHONE", "")

GROUP_NAMES = [
    "Sales Execution-Region 1",
    "Sales Execution-Region 2",
    "Sales Execution-Region 3",
    "Sales Execution-Region 4",
    "Sales Execution-Region 5",
    "Sales Execution-Region 6",
]

# ============ DATE FILTER OPTIONS ============
# (Uncomment the ONE option you want to use)

# --- OPTION 1: Today Only (Midnight to Now) ---
START_DATE = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
END_DATE = None

# --- OPTION 2: Yesterday Only ---
# START_DATE = (datetime.now() - timedelta(days=1)).replace(hour=0, minute=0, second=0)
# END_DATE = (datetime.now() - timedelta(days=1)).replace(hour=23, minute=59, second=59)

# --- OPTION 3: Last 7 Days ---
# START_DATE = datetime.now() - timedelta(days=7)
# END_DATE = None

# --- OPTION 4: Specific Date Range (e.g. Aug 1 to Aug 5) ---
# START_DATE = datetime(2026, 8, 1)
# END_DATE = datetime(2026, 8, 5, 23, 59, 59)

# --- OPTION 5: All History (No Limit) ---
# START_DATE = None
# END_DATE = None

# Telegram stores times in UTC. Set your local timezone offset (hours) to convert.
# Cambodia/Bangkok (ICT) is UTC+7
LOCAL_UTC_OFFSET_HOURS = 7

# Max seconds between a photo post and location pin from the same sender
# to be considered the same visit (default: 10 minutes)
LOCATION_MATCH_WINDOW_SECONDS = 600

OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ============ END CONFIG ============


def parse_caption(caption: str):
    """Split caption into (depot_name, contact)."""
    depot, contact = "", ""
    if not caption:
        return depot, contact

    lines = [l.strip() for l in caption.splitlines() if l.strip()]
    phone_pattern = re.compile(r"(\+?\d[\d\s]{6,})")

    remaining_lines = []
    for line in lines:
        m = phone_pattern.search(line)
        if m and not contact:
            contact = m.group(1).replace(" ", "")
            # Preserve text on the same line before/after phone number
            rest = (line[:m.start()] + " " + line[m.end():]).strip()
            rest = re.sub(r"(?i)\b(tel|phone|contact|លេខទូរស័ព្ទ)\b[:\s-]*", "", rest).strip(" :-/,\t")
            if rest:
                remaining_lines.append(rest)
        else:
            remaining_lines.append(line)

    if remaining_lines:
        depot = remaining_lines[0]

    return depot, contact



def get_sender_name(sender):
    """Format Telegram user profile name."""
    if not sender:
        return "Unknown"
    if isinstance(sender, User):
        first = sender.first_name or ""
        last = sender.last_name or ""
        full = f"{first} {last}".strip()
        return full if full else (sender.username or "Unknown")
    return getattr(sender, 'title', 'Unknown')


def to_local(utc_dt):
    """Convert UTC datetime to local time (using LOCAL_UTC_OFFSET_HOURS)."""
    return utc_dt + timedelta(hours=LOCAL_UTC_OFFSET_HOURS)


def extract_geo(msg):
    """Extract (lat, lng) from a Telegram location message, or None if not a location."""
    if isinstance(msg.media, (MessageMediaGeo, MessageMediaGeoLive)):
        geo = msg.media.geo
        if geo and hasattr(geo, 'lat'):
            return round(geo.lat, 6), round(geo.long, 6)
    if isinstance(msg.media, MessageMediaVenue):
        geo = msg.media.geo
        if geo and hasattr(geo, 'lat'):
            return round(geo.lat, 6), round(geo.long, 6)
    return None


def extract_region(group_name: str):
    """Extract region number from group name (e.g. 'Sales Execution-Region 4' -> 4)."""
    m = re.search(r"Region\s*(\d+)", group_name, re.IGNORECASE)
    if m:
        return int(m.group(1))
    return group_name


def save_excel_timestamped(df, daily_total, daily_by_salesman, output_dir="output"):
    """Save Excel report with timestamp into output folder."""
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.join(output_dir, f"depot_visits_{timestamp}.xlsx")

    with pd.ExcelWriter(filename, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Visits", index=False)
        daily_total.to_excel(writer, sheet_name="Daily Summary", index=False)
        daily_by_salesman.to_excel(writer, sheet_name="Daily by Salesman", index=False)

    print(f"✓ Excel Report successfully saved to: {filename}")
    return filename


def get_group_entities(client, target_names):
    """Fetch all dialogs to populate cache and match group titles flexibly."""
    print("Fetching joined Telegram chats...")
    dialogs = client.get_dialogs()

    entity_map = {}
    print("\n--- Found Telegram Chats in Account ---")
    matched_chats = []
    for d in dialogs:
        title = d.title or ""
        if title.strip():
            entity_map[title.strip().lower()] = d.entity
            if any(term in title.lower() for term in ["sales", "execution", "region", "depot"]):
                matched_chats.append(f"  • Found chat: \"{title}\"")

    if matched_chats:
        for c in matched_chats:
            print(c)
    else:
        print("  (No chats matching 'sales', 'execution', 'region', or 'depot' found)")
        print("  (Showing top 10 joined chats:)")
        for d in dialogs[:10]:
            name = d.title or getattr(d, 'name', 'Unnamed')
            print(f"  - \"{name}\"")

    targets = {}
    for target_name in target_names:
        target_lower = target_name.strip().lower()
        if target_lower in entity_map:
            targets[target_name] = entity_map[target_lower]
        else:
            found = None
            for title_lower, ent in entity_map.items():
                if title_lower and (target_lower in title_lower or (len(title_lower) >= 4 and title_lower in target_lower)):
                    found = ent
                    break
            targets[target_name] = found

    return targets


def scrape_group_fast(client, entity, group_name):
    """Scrape group: collect photo posts + location pins, match them by sender + time."""
    print(f"\n--- Scraping: {group_name} ---")

    photo_batches = []
    albums = defaultdict(list)
    # key: (sender_id, date_str) -> list of (timestamp, lat, lng)
    location_by_sender = defaultdict(list)

    for msg in client.iter_messages(entity, limit=None):
        msg_date_utc = msg.date.replace(tzinfo=None) if msg.date else None
        if msg_date_utc:
            msg_date_local = to_local(msg_date_utc)
            if END_DATE and msg_date_local > END_DATE:
                continue
            if START_DATE and msg_date_local < START_DATE:
                break

        # Collect photo messages
        if isinstance(msg.media, MessageMediaPhoto):
            if msg.grouped_id:
                albums[msg.grouped_id].append(msg)
            else:
                photo_batches.append([msg])

        # Collect location messages
        geo = extract_geo(msg)
        if geo and msg.sender_id and msg_date_utc:
            local_dt = to_local(msg_date_utc)
            date_str = local_dt.strftime("%Y-%m-%d")
            location_by_sender[(msg.sender_id, date_str)].append(
                (msg_date_utc, geo[0], geo[1])
            )

    all_batches = list(albums.values()) + photo_batches
    loc_count = sum(len(v) for v in location_by_sender.values())
    print(f"Found {len(all_batches)} photo post(s) and {loc_count} location pin(s).")

    user_cache = {}
    visits = []

    for batch in all_batches:
        batch.sort(key=lambda m: m.id)
        caption = next((m.text for m in batch if m.text), "")
        depot, contact = parse_caption(caption)

        first_msg = batch[0]
        sender_id = first_msg.sender_id
        photo_time_utc = first_msg.date.replace(tzinfo=None)
        photo_time_local = to_local(photo_time_utc)
        date_str = photo_time_local.strftime("%Y-%m-%d")
        time_str = photo_time_local.strftime("%H:%M")

        if sender_id not in user_cache:
            sender = first_msg.get_sender()
            user_cache[sender_id] = get_sender_name(sender)
        salesman = user_cache[sender_id]

        # Match closest location pin from same sender on same day within time window
        lat, lng, loc_time_str = "", "", ""
        key = (sender_id, date_str)
        if key in location_by_sender:
            best = None
            best_diff = float('inf')
            for (loc_time_utc, loc_lat, loc_lng) in location_by_sender[key]:
                diff = abs((loc_time_utc - photo_time_utc).total_seconds())
                if diff < best_diff and diff <= LOCATION_MATCH_WINDOW_SECONDS:
                    best_diff = diff
                    best = (loc_lat, loc_lng, to_local(loc_time_utc).strftime("%H:%M"))
            if best:
                lat, lng, loc_time_str = best

        blank_reason = ""
        if not depot:
            if not caption or not caption.strip():
                blank_reason = "No caption on photo"
            elif contact:
                blank_reason = "Phone number only (no depot name in caption)"
            else:
                blank_reason = "No depot name found in caption"

        visits.append({
            "Date": date_str,
            "Visit Time": time_str,
            "Location Time": loc_time_str,
            "Region": extract_region(group_name),
            "Salesman": salesman,
            "Depot": depot,
            "Contact": contact,
            "Latitude": lat,
            "Longitude": lng,
            "Blank Depot Reason": blank_reason,
        })

    matched = sum(1 for v in visits if v["Latitude"] != "")
    print(f"  ✓ Extracted {len(visits)} visit records ({matched} with GPS location).")
    return visits


def main():
    client = TelegramClient("depot_session", API_ID, API_HASH)
    client.start(phone=PHONE_NUMBER)

    targets = get_group_entities(client, GROUP_NAMES)

    start_time = time.time()
    all_visits = []
    for group_name in GROUP_NAMES:
        entity = targets.get(group_name)
        if not entity:
            print(f"\nCould not find chat matching '{group_name}' in your Telegram account chats.")
            continue

        try:
            all_visits.extend(scrape_group_fast(client, entity, group_name))
        except Exception as e:
            print(f"Could not scrape {group_name}: {e}")

    client.disconnect()

    elapsed = time.time() - start_time
    print(f"\n========================================")
    print(f"⚡ COMPLETED IN {elapsed:.2f} SECONDS!")
    print(f"Total Depot Visits Found: {len(all_visits)}")
    print(f"========================================\n")

    df = pd.DataFrame(all_visits)
    if df.empty:
        print("\nNo visits found for the selected date range.")
        return

    df = df.sort_values(["Date", "Region", "Salesman"]).reset_index(drop=True)

    daily_total = df.groupby("Date").size().reset_index(name="Total Visits")
    daily_by_salesman = (
        df.groupby(["Date", "Region", "Salesman"]).size().reset_index(name="Visits")
    )
    daily_by_salesman = daily_by_salesman[["Date", "Region", "Salesman", "Visits"]]

    save_excel_timestamped(df, daily_total, daily_by_salesman, OUTPUT_DIR)


if __name__ == "__main__":
    main()
