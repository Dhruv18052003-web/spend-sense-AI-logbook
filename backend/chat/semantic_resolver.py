import logging
import re
from semantic.models import semanticConcept
import json 
from openai import OpenAI

logger = logging.getLogger(__name__)

MISC_SEMANTIC_ID = "miscellaneous"
SEMANTIC_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,99}$")
client = OpenAI()

SYSTEM_PROMPT = """
You are a semantic classification engine for a household expense system.

Your task:
- Given a raw expense label and a list of existing semantic concepts,
  decide whether the label belongs to one of them.
- If none fit, propose a NEW semantic concept.

Rules:
- Prefer existing semantic concepts if reasonably related.
- Only create a new concept if none are suitable.
- Semantic IDs must be:
    - lowercase
    - snake_case
    - generic (reusable, not brand-specific)
- Do NOT be too specific.
- Do NOT include explanations.
- Respond with ONLY valid JSON.

Output format (match existing):
{{
  "action": "match",
  "semantic_id": "<existing_semantic_id>"
}}

Output format (create new):
{{
  "action": "create",
  "semantic_id": "<new_semantic_id>",
  "description": "<short description of new semantic id>"
}}
"""


def get_miscellaneous_concept() -> semanticConcept:
    """Return the catch-all concept, creating it if it does not exist yet."""
    concept, _ = semanticConcept.objects.get_or_create(
        semantic_id=MISC_SEMANTIC_ID,
        defaults={"description": "Expenses that do not fit any other category"},
    )
    return concept


def resolve_semantic(user ,raw_label:str) -> semanticConcept:

    """
    Resolves raw_label to a SemanticConcept.
    Matches existing or creates a new one if needed.
    """

    logger.debug("raw_label: %s", raw_label)

    existing_semantic_concepts = list(
        semanticConcept.objects.values('semantic_id', 'description')
    )
    logger.debug("existing_semantic_count: %s", len(existing_semantic_concepts))

    user_prompt = {
        "raw_label": raw_label,
        "existing_semantic_concepts": existing_semantic_concepts
    }

    response = client.chat.completions.create(
        model= 'gpt-5-mini',
        messages = [
            {
                "role": "system", 
                "content": SYSTEM_PROMPT
            },
            {
                "role":"user",
                "content": json.dumps(user_prompt)
            }
        ],
        temperature = 1
    )

    raw_output = response.choices[0].message.content.strip()
    logger.debug("raw_output: %s", raw_output)

    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError:
        logger.warning("parse_failed -> fallback miscellaneous")
        return get_miscellaneous_concept()

    if not isinstance(parsed, dict):
        logger.warning("unexpected_output_type -> fallback miscellaneous")
        return get_miscellaneous_concept()

    logger.debug("parsed_output: %s", parsed)
    action = parsed.get("action")
    semantic_id = parsed.get("semantic_id")

    if action == "match":
        concept = semanticConcept.objects.filter(semantic_id=semantic_id).first()
        if concept is None:
            logger.warning("matched unknown semantic_id=%r -> fallback miscellaneous", semantic_id)
            return get_miscellaneous_concept()
        logger.debug("action=match semantic_id: %s", semantic_id)
        return concept

    if action == "create":
        if not isinstance(semantic_id, str) or not SEMANTIC_ID_RE.match(semantic_id):
            logger.warning("invalid new semantic_id=%r -> fallback miscellaneous", semantic_id)
            return get_miscellaneous_concept()
        description = parsed.get("description")
        description = description.strip() if isinstance(description, str) else ""
        logger.debug("action=create semantic_id: %s", semantic_id)
        concept, _ = semanticConcept.objects.get_or_create(
            semantic_id=semantic_id,
            defaults={"description": description},
        )
        return concept

    logger.warning("unknown_action=%r -> fallback miscellaneous", action)
    return get_miscellaneous_concept()
