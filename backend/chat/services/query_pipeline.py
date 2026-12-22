import logging
from datetime import date, timedelta

from django.db.models import Sum
from records.models import Records

from chat.query_extractor import extract_query
from chat.query_response_generator import generate_query_response
from chat.query_semantic_agent import select_semantic_ids

logger = logging.getLogger(__name__)

LIST_LIMIT = 50
MAX_LAST_N_DAYS = 366


def resolve_time_range(time_range: dict, today: date):
    """
    Returns (start, end) dates, or None if the range is missing or unusable.
    """
    if not isinstance(time_range, dict):
        return None

    range_type = time_range.get("type")
    value = time_range.get("value")

    if range_type == "today":
        return today, today

    if range_type == "yesterday":
        y = today - timedelta(days=1)
        return y, y

    if range_type == "this_month":
        return today.replace(day=1), today

    if range_type == "last_month":
        last_month_end = today.replace(day=1) - timedelta(days=1)
        return last_month_end.replace(day=1), last_month_end

    if range_type == "last_n_days":
        if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_LAST_N_DAYS:
            return today - timedelta(days=value), today
        return None

    return None


def answer_query(user, user_message: str, currency: str, today: date) -> str:
    """
    Answers a spending question and returns the reply text.

    Read-only. AI failures (openai.OpenAIError) propagate to the caller.
    """
    unsupported = {"event": "query_unsupported"}

    query = extract_query(user_message, today=today)
    logger.debug("extracted_query: %s", query)

    query_type = query.get("query_type")
    metric = query.get("metric")
    phrase = query.get("semantic_concept")
    time_range = query.get("time_range")

    if not query_type or not metric or not time_range:
        logger.warning("query missing type/metric/time_range -> query_unsupported")
        return generate_query_response(user_message, unsupported)

    dates = resolve_time_range(time_range, today)
    if dates is None:
        logger.warning("unusable time_range=%s -> query_unsupported", time_range)
        return generate_query_response(user_message, unsupported)
    start_date, end_date = dates

    qs = Records.objects.filter(user=user, spent_at__range=(start_date, end_date))

    if phrase:
        ids = select_semantic_ids(user_message, phrase)
        qs = qs.filter(semantic_concept__semantic_id__in=ids)

    if query_type == "aggregate" and metric == "total_spent":
        event_data = {
            "event": "query_result",
            "query_type": "aggregate",
            "metric": "total_spent",
            "amount": float(qs.aggregate(total=Sum("amount"))["total"] or 0),
            "currency": currency,
            "semantic_concept": phrase,
            "time_range": time_range,
        }
    elif query_type == "list":
        total_count = qs.count()
        records = qs.select_related("semantic_concept").order_by("-spent_at", "-id")[:LIST_LIMIT]
        event_data = {
            "event": "query_result",
            "query_type": "list",
            "currency": currency,
            "records": [
                {
                    "item": r.raw_label,
                    "amount": float(r.amount),
                    "spent_at": r.spent_at.isoformat(),
                    "semantic_concept": r.semantic_concept.semantic_id,
                }
                for r in records
            ],
            "total_count": total_count,
            "truncated": total_count > LIST_LIMIT,
            "semantic_concept": phrase,
            "time_range": time_range,
        }
    elif query_type == "boolean" and metric == "spent_any":
        event_data = {
            "event": "query_result",
            "query_type": "boolean",
            "metric": "spent_any",
            "result": qs.exists(),
            "semantic_concept": phrase,
            "time_range": time_range,
        }
    else:
        logger.warning("unsupported query_type/metric: %s/%s", query_type, metric)
        event_data = unsupported

    logger.debug("event_data: %s", event_data)
    return generate_query_response(user_message, event_data)
