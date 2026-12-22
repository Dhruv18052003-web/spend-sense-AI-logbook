"""Per-user time zone helpers. A user's "today" depends on where they are."""
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings


def is_valid_timezone(name) -> bool:
    if not isinstance(name, str) or not name.strip():
        return False
    try:
        ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def get_user_timezone(user) -> ZoneInfo:
    """The user's saved time zone, or the server default (settings.TIME_ZONE)."""
    profile = getattr(user, "profile", None)
    name = getattr(profile, "timezone", "") if profile else ""
    if is_valid_timezone(name):
        return ZoneInfo(name.strip())
    return ZoneInfo(settings.TIME_ZONE)


def user_today(user) -> date:
    return datetime.now(get_user_timezone(user)).date()
