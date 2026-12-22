import json
import logging
import re

from chat.llm import client
from semantic.models import semanticConcept

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
You are a category selection engine for a household expense system.

You receive:
- the user's question
- the category phrase extracted from it
- the list of all existing categories (semantic_id and description)

Your task: choose which existing categories the question is about.

Rules:
- Only choose semantic_ids from the provided list. Never invent ids.
- Specific question (e.g. "packaged snacks"): choose only the matching category.
- Broad question (e.g. "food", "travel"): choose every related category.
- If nothing is related, return an empty list.
- Respond with ONLY valid JSON, no explanations.

Output format:
{{
  "semantic_ids": ["id_1", "id_2"]
}}
"""


def _fallback_ids(phrase: str, all_ids: list) -> list:
    """No-AI fallback: categories whose id contains the phrase."""
    needle = re.sub(r"[^a-z0-9]+", "_", (phrase or "").lower()).strip("_")
    if not needle:
        return []
    return [sid for sid in all_ids if needle in sid]


def select_semantic_ids(user_message: str, phrase: str) -> list:
    """
    One AI call that replaces resolve -> scope -> expand.

    Returns a list of existing semantic_ids (possibly empty). Never creates
    categories, so a question can no longer add junk to the shared list.
    Unusable AI output falls back to a plain substring match.
    """
    concepts = list(semanticConcept.objects.values("semantic_id", "description"))
    all_ids = [c["semantic_id"] for c in concepts]

    payload = {
        "user_query": user_message,
        "semantic_phrase": phrase,
        "available_categories": concepts,
    }
    response = client.chat.completions.create(
        model="gpt-5-mini",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload)},
        ],
        temperature=1,
    )
    raw_output = response.choices[0].message.content.strip()
    logger.debug("raw_output: %s", raw_output)

    try:
        parsed = json.loads(raw_output)
        ids = parsed.get("semantic_ids") if isinstance(parsed, dict) else None
        if isinstance(ids, list):
            valid = [sid for sid in ids if isinstance(sid, str) and sid in all_ids]
            logger.debug("selected_ids: %s", valid)
            return valid
    except json.JSONDecodeError:
        pass

    logger.warning("unusable output -> substring fallback for phrase=%r", phrase)
    return _fallback_ids(phrase, all_ids)
