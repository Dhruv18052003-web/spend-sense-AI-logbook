DEFAULT_CURRENCY = "INR"


def get_user_currency(user) -> str:
    """The user's saved currency code, or INR if they have no profile."""
    profile = getattr(user, "profile", None)
    if profile and profile.currency:
        return profile.currency
    return DEFAULT_CURRENCY
