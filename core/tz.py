"""Country -> timezone helpers (pytz ka country database use karta hai)."""
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import pytz


@lru_cache(maxsize=1)
def countries():
    """[(code, name)] name ke hisaab se sorted."""
    return sorted(pytz.country_names.items(), key=lambda kv: kv[1])


def country_name(code):
    return pytz.country_names.get(code or "", "")


def timezones_for(code):
    return list(pytz.country_timezones.get((code or "").upper(), []))


def is_valid_timezone(name):
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def offset_label(name):
    """'UTC+05:00' jaisa label (abhi ke waqt ke mutabiq, DST ke saath)."""
    try:
        off = datetime.now(ZoneInfo(name)).utcoffset()
    except Exception:
        return ""
    mins = int(off.total_seconds() // 60)
    sign = "+" if mins >= 0 else "-"
    mins = abs(mins)
    return f"UTC{sign}{mins // 60:02d}:{mins % 60:02d}"


def tz_label(name):
    return f"{name.split('/')[-1].replace('_', ' ')} ({offset_label(name)})"


@lru_cache(maxsize=1)
def _all_country_tz_map():
    return {code: timezones_for(code) for code, _ in countries()}


def country_tz_json():
    """JS ke liye: {code: [[tzname, label], ...]} (label me live offset)."""
    return {code: [[z, tz_label(z)] for z in zones] for code, zones in _all_country_tz_map().items() if zones}


def country_for_timezone(name):
    for code, zones in _all_country_tz_map().items():
        if name in zones:
            return code
    return ""
