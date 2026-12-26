import re
import requests
from datetime import datetime, timedelta
from typing import Optional, Text, Tuple, Dict, Any, List

DJANGO_API_BASE = "http://host.docker.internal:8000/api"


def parse_appointment_date(raw_date: Text) -> Text:
    text = (raw_date or "").strip().lower()
    if not text or text.isdigit():
        return None

    
    today = datetime.now().date()

    if text in ("today", ""):
        return today.strftime("%Y-%m-%d")
    if text == "tomorrow":
        return (today + timedelta(days=1)).strftime("%Y-%m-%d")
    if text in ("day after tomorrow", "in two days"):
        return (today + timedelta(days=2)).strftime("%Y-%m-%d")
    if text in ("yesterday", "day before yesterday") or \
        any(word in text for word in ["last", "previous"]):
        return None  # Past dates are not valid for appointments

    # Standard numeric and month-name formats (e.g., "2026-12-25", "25 december", "25 dec 2026")
    formats = [
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d %B %Y",
        "%d %b %Y",
        "%d %B",
        "%d %b",
    ]
    for fmt in formats:
        try:
            parsed_date = datetime.strptime(text, fmt).date()
            if "%Y" not in fmt:
                parsed_date = parsed_date.replace(year=today.year)
                if parsed_date < today:
                    parsed_date = parsed_date.replace(year=today.year + 1)
            return parsed_date.strftime("%Y-%m-%d") if parsed_date >= today else None
        except ValueError:
            continue
        
    # Weekday names like "friday", "monday"
    weekdays = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }

    day_key = text.removeprefix("next ").removeprefix("this ").strip()
    if day_key in weekdays:
        days_ahead = (weekdays[day_key] - today.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7  # next occurrence
        return (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

    return None

def parse_appointment_time(time_str: Text) -> Optional[Text]:
    """
    Converts user time inputs ('10:30 AM', '11PM', '4 pm', '4.15', '2 30', '16:15')
    into 24-hour 'HH:MM' format for Django/MySQL.
    """
    if not time_str:
        return None

    clean = time_str.strip().upper()

    # Normalize 'A.M.' / 'P.M.' -> 'AM' / 'PM'
    clean = re.sub(r"([AP])\.?\s*M\.?", r"\1M", clean)

    # Insert a space before AM/PM when missing (e.g., '11PM' -> '11 PM', '4:15PM' -> '4:15 PM')
    clean = re.sub(r"(\d)\s*(AM|PM)\b", r"\1 \2", clean)

    # Check if user explicitly included AM or PM
    has_meridiem = bool(re.search(r"\b(AM|PM)\b", clean))

    # Normalize dots or spaces between hour and minute (e.g. '4.15' or '2 30' -> '2:30')
    clean = re.sub(r"(\d{1,2})[.\s]+(\d{2})", r"\1:\2", clean)
    # Normalize compact 3–4 digit times (e.g. '930' -> '9:30', '1030' -> '10:30')
    clean = re.sub(r"\b(\d{1,2})(\d{2})\b", r"\1:\2", clean)
    clean = re.sub(r"\s+", " ", clean).strip()

    formats = ("%I:%M %p", "%I %p") if has_meridiem else ("%H:%M", "%H")
    for fmt in formats:
        try:
            dt = datetime.strptime(clean, fmt)
            # Heuristic: clinic hours 1–7 without AM/PM usually mean PM
            if not has_meridiem and 1 <= dt.hour <= 7:
                dt = dt.replace(hour=dt.hour + 12)

            if dt.hour < 9 or dt.hour > 18:
                return None  # Outside clinic hours
            
            return dt.strftime("%H:%M")

        except ValueError:
            continue

    return None

def parse_timing_range(timing_str: Text) -> Optional[Tuple[int, int]]:
    """
    Converts a shift string like '10 AM - 1 PM' or '2:30 PM - 6:00 PM'
    into a (start_time, end_time) tuple (both int vals). Returns None if parsing fails.
    """
    if not timing_str or "-" not in timing_str:
        return None

    parts = timing_str.split("-", 1)
    formats = ("%I:%M %p", "%I %p", "%H:%M")

    def _to_mins(val: Text) -> Optional[int]:
        clean = val.strip().upper()
        for fmt in formats:
            try:
                t = datetime.strptime(clean, fmt).time()
                return t.hour * 60 + t.minute
            except ValueError:
                continue
        return None

    start_mins = _to_mins(parts[0])
    end_mins = _to_mins(parts[1])
    if start_mins is not None and end_mins is not None:
        return (start_mins, end_mins)
    return None

def check_doctor_availability(
    specialty: Text,
    parsed_time: Text,
    api_base: Text = DJANGO_API_BASE,
) -> Tuple[bool, Optional[Text]]:
    """
    Fetches doctors for a specialty and checks if parsed_time ('HH:MM')
    falls inside any doctor's timing slot.

    Returns:
        (is_available, error_message)
    """
    try:
        resp = requests.get(
            f"{api_base}/doctors/",
            params={"specialty": specialty},
            timeout=5,
        )
        resp.raise_for_status()
        doctors = resp.json()
    except requests.RequestException as e:
        print(f"[DOCTORS CHECK ERROR] {e}", flush=True)
        return (
            False,
            "Sorry, I couldn't check doctor availability right now. Please try again.",
        )

    if not doctors:
        return (
            False,
            f"Sorry, there are no {specialty} doctors listed right now.",
        )

    req_h, req_m = map(int, parsed_time.split(":"))
    req_mins = req_h * 60 + req_m

    for doc in doctors:
        slot = parse_timing_range(doc.get("timings", ""))
        if not slot:
            continue
        start_mins, end_mins = slot
        if start_mins <= req_mins < end_mins:
            return (True, None)

    available_list = ", ".join(
        f"{doc['name']} ({doc['timings']})" for doc in doctors
    )
    return (
        False,
        (
            f"Sorry, no {specialty} doctor is available at that time. "
            f"Available timings are: {available_list}. Please choose a time within these slots."
        ),
    )

def fetch_specialties(api_base: Text = DJANGO_API_BASE) -> List[Dict[Text, Any]]:
    try:
        resp = requests.get(f"{api_base}/specialties/", timeout=5)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as e:
        print(f"[SPECIALTIES API ERROR] {e}", flush=True)
        return []

def resolve_specialty(user_input: Text, api_base: Text = DJANGO_API_BASE) -> Optional[Text]:
    """
    Accepts either a menu number ('1', '2', ...) or a specialty name ('ENT').
    Returns the exact Specialty.name from MySQL, or None if invalid.
    """
    text = (user_input or "").strip()
    specialties = fetch_specialties(api_base)
    if not specialties:
        return None

    # If user typed a number like "1", "2", ...
    if text.isdigit():
        idx = int(text) - 1
        if 0 <= idx < len(specialties):
            return specialties[idx]["name"]
        return None

    # Fallback: if user typed the specialty name directly (case-insensitive)
    for spec in specialties:
        if spec["name"].lower() == text.lower():
            return spec["name"]
    return None