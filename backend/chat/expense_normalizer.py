from datetime import date, datetime

def parse_spent_at(value):
    """YYYY-MM-DD string -> date, or None if missing/malformed."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def normalize_expense(extracted: dict, today: date | None = None) -> dict:
    """
    Fixes and normalizes extracted expense data.

    Rules:
    - If spent_at is None → set to today
    - amount must not be None
    - raw_label must not be None
    """

    if extracted["raw_label"] is None:
        raise ValueError("Expense item not understood")

    if extracted["amount"] is None:
        raise ValueError("Expense amount not understood")

    #THIS IS THE FIX YOU KEPT ASKING FOR
    if extracted["spent_at"] is None:
        spent_at = (today or date.today())
    else:
        # convert YYYY-MM-DD string to date object; a malformed date from
        # the LLM falls back to today instead of failing the request
        try:
            spent_at = datetime.strptime(
                extracted["spent_at"], "%Y-%m-%d"
            ).date()
        except (TypeError, ValueError):
            spent_at = (today or date.today())

    return {
        "raw_label": extracted["raw_label"],
        "amount": extracted["amount"],
        "spent_at": spent_at
    }
