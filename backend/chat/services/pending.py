"""Short-term memory for follow-up questions ("How much did the coffee cost?" -> "50")."""
import logging
import re
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from chat.models import PendingEntry
from chat.services.expense_pipeline import parse_positive_amount

logger = logging.getLogger(__name__)

# 50 | 50.5 | 1,250 | Rs 50 | Rs. 50 | INR 50 | 50 rs | 50 rupees | ₹50 | 50/-
_BARE_AMOUNT = re.compile(
    r"^(?:rs\.?|inr|₹|\$|€|£)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:/-|rs\.?|inr|rupees?|rupaye|₹)?$",
    re.IGNORECASE,
)
# Short replies that are clearly not the name of an item.
NOT_AN_ITEM = {
    "hi", "hii", "hello", "hey", "namaste", "ram ram", "thanks", "thank you", "thx", "thankyou",
    "dhanyavad", "shukriya", "ok", "okay", "k", "cancel", "stop", "no", "nope", "nahi", "nahin",
    "never mind", "nevermind", "rehne do", "yes", "haan", "ha", "help",
}
MAX_ITEM_WORDS = 5
MAX_ITEM_CHARS = 60


def parse_bare_amount(text: str):
    """A message that is only an amount -> Decimal, else None."""
    match = _BARE_AMOUNT.match((text or "").strip())
    if not match:
        return None
    return parse_positive_amount(match.group(1).replace(",", ""))


def parse_item_candidate(text: str):
    """
    A short, number-free phrase that is plausibly the name of an item
    ("coffee"), else None. Only used right after the app asked what was bought,
    so any short phrase except greetings, thanks and cancellations counts.
    """
    text = (text or "").strip()
    if not text or len(text) > MAX_ITEM_CHARS or "?" in text:
        return None
    if re.search(r"\d", text) or len(text.split()) > MAX_ITEM_WORDS:
        return None
    text = text.lower()
    if text.strip(" .!") in NOT_AN_ITEM:
        return None
    return text


def get_active(user):
    """The user's pending entry, or None. Expired entries are deleted."""
    entry = PendingEntry.objects.filter(user=user).first()
    if entry is None:
        return None
    ttl = timedelta(minutes=settings.PENDING_ENTRY_TTL_MINUTES)
    if timezone.now() - entry.updated_at > ttl:
        entry.delete()
        logger.debug("pending entry expired user_id=%s", user.pk)
        return None
    return entry


def remember(user, kind, source_message, raw_label="", amount=None, spent_at=None):
    PendingEntry.objects.update_or_create(
        user=user,
        defaults={
            "kind": kind,
            "raw_label": raw_label or "",
            "amount": amount if isinstance(amount, Decimal) else None,
            "spent_at": spent_at,
            "source_message": source_message,
        },
    )


def clear(user):
    PendingEntry.objects.filter(user=user).delete()
