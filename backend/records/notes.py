"""Plain-text chat notes for edits and deletes. No AI involved, so they are exact."""
from decimal import Decimal


def _money(currency: str, value: Decimal) -> str:
    return f"{currency} {Decimal(value):.2f}"


def describe_edit(old: dict, new: dict, currency: str, balance) -> str | None:
    """
    old/new: dicts with raw_label, amount, spent_at, semantic_concept.
    Returns None when nothing actually changed.
    """
    parts = []
    if old["raw_label"] != new["raw_label"]:
        parts.append(f'item "{old["raw_label"]}" → "{new["raw_label"]}"')
    if old["amount"] != new["amount"]:
        parts.append(f"amount {_money(currency, old['amount'])} → {_money(currency, new['amount'])}")
    if old["spent_at"] != new["spent_at"]:
        parts.append(f"date {old['spent_at']} → {new['spent_at']}")
    if old["semantic_concept"] != new["semantic_concept"]:
        parts.append(f"category {old['semantic_concept']} → {new['semantic_concept']}")
    if not parts:
        return None
    return f'Edited "{new["raw_label"]}": ' + ", ".join(parts) + f". Balance: {currency} {balance}."


def describe_delete(label: str, amount, currency: str, balance) -> str:
    return f'Deleted "{label}" ({_money(currency, amount)}). Balance: {currency} {balance}.'
