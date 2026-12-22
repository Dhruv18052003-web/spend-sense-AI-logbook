from django.db import models
from django.conf import settings
# Create your models here.

class ChatLogs(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='chat_logs'
    )

    # Blank for notes the app adds on its own (e.g. after an expense is edited).
    user_prompt = models.TextField(blank=True)
    ai_response = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} - {self.user_prompt} - {self.ai_response}"


class PendingEntry(models.Model):
    """
    A half-finished expense or income the app asked the user to complete,
    e.g. "Bought coffee" -> "How much did the coffee cost?". The next short
    reply ("50") finishes it. One per user; expires after PENDING_ENTRY_TTL_MINUTES.
    """

    KIND_EXPENSE = "expense"
    KIND_INCOME = "income"
    KIND_CHOICES = [(KIND_EXPENSE, "expense"), (KIND_INCOME, "income")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pending_entry",
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    raw_label = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    spent_at = models.DateField(null=True, blank=True)
    # The message that started the entry. Used so the confirmation reply
    # mirrors the language the user first wrote in.
    source_message = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} pending {self.kind}"
