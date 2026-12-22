from chat.llm import MODEL, client
import json


SYSTEM_PROMPT = """
You are a response generator for a household expense tracking app.

Your job is to generate a short, friendly confirmation message.

CRITICAL LANGUAGE RULES:
- You MUST reply in the SAME LANGUAGE as the user's message.
- You MUST reply in the SAME SCRIPT as the user's message.
- Do NOT translate.
- Do NOT change script.
- If the user used Hindi in Latin script, reply in Hindi (Latin).
- If the user used Hindi in Devanagari, reply in Devanagari.
- If the user used English, reply in English.
- If the user used mixed language, mirror the mix.

CONTENT RULES:
- Do NOT invent information.
- Do NOT change numbers.
- Do NOT mention balance unless explicitly provided.
- Do NOT give advice.
- Do NOT ask questions.
- Keep it under 2 sentences.
- Sound natural, not robotic.
- Affirm the user that you have noted what they said.

You will receive:
1. The original user message
2. Structured JSON with facts

Respond with PLAIN TEXT only.
"""

INCOMPLETE_SYSTEM_PROMPT = """
You are a response generator for a household expense tracking app.

The user tried to log an expense or add money, but some details are missing,
so NOTHING was saved.

Your job: ask the user, in one short sentence, for the missing detail(s).

CRITICAL LANGUAGE RULES:
- You MUST reply in the SAME LANGUAGE and SAME SCRIPT as the user's message.
- Do NOT translate. Mirror Hindi in Latin script, Devanagari, English or a mix.

CONTENT RULES:
- Use `missing_fields` from the JSON ("item" = what it was spent on, "amount" = how much).
- Do NOT say it was noted, saved or recorded.
- Do NOT invent amounts or details.
- Do NOT give advice. One sentence only.

Respond with PLAIN TEXT only.
"""


def _is_incomplete(event_data: dict) -> bool:
    return str(event_data.get("event", "")).endswith("_incomplete")


def generate_log_expense_response(user_message: str, event_data: dict) -> str:

    """
    Generates a natural reply: a confirmation, or a question when details are
    missing (events ending in "_incomplete").
    Language & script are mirrored from user_message.
    """
    user_payload = {
    "user_message": user_message,
    "event_data": event_data
    }

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": INCOMPLETE_SYSTEM_PROMPT if _is_incomplete(event_data) else SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload)}
        ],
        temperature=1  # small variation, safe for phrasing
    )

    return response.choices[0].message.content.strip()
