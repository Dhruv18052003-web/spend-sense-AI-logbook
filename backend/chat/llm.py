"""Single shared OpenAI client with a timeout and bounded retries.

The SDK retries connection errors, 408, 409, 429 and 5xx responses with
exponential backoff. Without a timeout a stalled request would hang a worker.
"""
from django.conf import settings
from openai import OpenAI

MODEL = settings.OPENAI_MODEL

client = OpenAI(
    timeout=settings.OPENAI_TIMEOUT_SECONDS,
    max_retries=settings.OPENAI_MAX_RETRIES,
)
