from decimal import Decimal, InvalidOperation

from chat.expense_extractor import extract_expense
from chat.expense_normalizer import normalize_expense, parse_spent_at
from chat.semantic_resolver import resolve_semantic
from users.timezones import user_today


def parse_positive_amount(value):
    """
    Returns a Decimal > 0 rounded to 2 places, or None if the value is
    missing, not a number, not finite, or not positive.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    amount = amount.quantize(Decimal("0.01"))
    return amount if amount > 0 else None


def process_expense_message(user, user_message: str):
    """
    Orchestrates the full expense-processing pipeline.

    This function:
    - Assumes intent is log_expense
    - Extracts expense
    - Validates the label and amount
    - Normalizes data
    - Resolves semantic concept

    Returns a dict ready for DB persistence. If the item or a valid
    positive amount is missing, `raw_label` / `amount` are None and the
    caller should ask the user for the missing details.
    """

    #1 Extract raw expense info using LLM
    today = user_today(user)
    extracted = extract_expense(user_message, today=today)

    #2 Validate: a missing/invalid label or amount is a normal user case, not an error
    label = extracted.get("raw_label")
    label = label.strip() if isinstance(label, str) else None
    amount = parse_positive_amount(extracted.get("amount"))

    if not label or amount is None:
        return {
            "raw_label": label or None,
            "amount": amount,
            "spent_at": parse_spent_at(extracted.get("spent_at")),
            "semantic_concept": None,
        }

    #3 Normalize (fix NULL date)
    normalized = normalize_expense(
        {**extracted, "raw_label": label, "amount": amount},
        today=today,
    )

    #4 Resolve semantic concept (match or create)
    semantic_concept = resolve_semantic(
        user=user,
        raw_label=normalized["raw_label"]
    )

    #5 Return final DB-ready object
    return {
        "raw_label": normalized["raw_label"],
        "amount": normalized["amount"],
        "spent_at": normalized["spent_at"],
        "semantic_concept": semantic_concept
    }
