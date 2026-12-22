import logging

from django.db import transaction
from openai import OpenAIError
from records.models import Records
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from users.models import Wallet
from users.timezones import user_today

from chat.add_money_extractor import add_money_extractor
from chat.intent_classifier import classify_intent
from chat.models import ChatLogs
from chat.response_generator import generate_log_expense_response
from chat.services.query_pipeline import answer_query
from chat.services.expense_pipeline import parse_positive_amount, process_expense_message
from chat.chitchat_response import generate_chitchat_response
from chat.gretting_response import generate_greeting_response

logger = logging.getLogger(__name__)


class ChatView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    def get(self, request):
        user = request.user
        limit_param = request.query_params.get("limit", "50")
        try:
            limit = int(limit_param)
        except (TypeError, ValueError):
            limit = 50

        limit = max(1, min(limit, 100))

        logs = list(
            ChatLogs.objects.filter(user=user)
            .order_by("-created_at")[:limit]
        )
        logs.reverse()

        messages = []
        for log in logs:
            messages.append({"role": "user", "content": log.user_prompt})
            messages.append({"role": "assistant", "content": log.ai_response})

        wallet, _ = Wallet.objects.get_or_create(user=user)
        currency_code = self._get_user_currency(user)

        return Response(
            {
                "messages": messages,
                "remaining_balance": str(wallet.balance),
                "currency": currency_code,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        try:
            return self._dispatch(request)
        except OpenAIError:
            # Raised before anything is saved (replies after a save are handled separately).
            logger.exception("openai_unavailable user_id=%s", request.user.pk)
            return Response(
                {"error": "The AI service is temporarily unavailable. Please try again in a moment."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    def _dispatch(self, request):
        user = request.user
        user_message = request.data.get("message")

        if not user_message:
            return Response(
                {"error": "message is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        intent_result = classify_intent(user_message)
        intent = intent_result.get("intent")
        # Message text is deliberately not logged at INFO (privacy); see DEBUG logs.
        logger.info("intent_classified user_id=%s intent=%s", user.pk, intent)

        if intent == "log_expense":
            return self.handle_log_expense(user, user_message)
        if intent == "add_money":
            return self.handle_add_money(user, user_message)
        if intent == "query_analysis":
            return self.handle_query(user, user_message)
        elif intent == "greetings": 
            return self.handle_greeting(user, user_message) 
        elif intent == "chitchat": 
            return self.handle_chitchat(user, user_message) 

        return Response(
            {"reply": "Sorry, I could not understand that."},
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def _safe_reply(generate, fallback, *args):
        """
        Used for replies generated AFTER data was saved. If the AI is down the
        user still gets a plain confirmation, so they do not retry and
        double-log the same expense.
        """
        try:
            return generate(*args)
        except OpenAIError:
            logger.exception("reply_generation_failed -> using fallback text")
            return fallback

    def _locked_wallet(self, user):
        """Fetch the user's wallet with a row lock. Call inside transaction.atomic()."""
        wallet, _ = Wallet.objects.select_for_update().get_or_create(user=user)
        return wallet

    def _get_user_currency(self, user):
        profile = getattr(user, "profile", None)
        if profile and profile.currency:
            return profile.currency
        return "INR"

    def handle_log_expense(self, user, user_message):
        result = process_expense_message(user, user_message)

        missing_fields = []
        if not result.get("raw_label"):
            missing_fields.append("item")
        if not result.get("amount"):
            missing_fields.append("amount")

        if missing_fields:
            event_data = {
                "event": "log_expense_incomplete",
                "missing_fields": missing_fields,
            }
            reply_text = generate_log_expense_response(user_message, event_data)
            ChatLogs.objects.create(
                user=user,
                user_prompt=user_message,
                ai_response=reply_text,
            )
            return Response({"reply": reply_text}, status=status.HTTP_200_OK)

        # DB writes only inside the transaction. The row lock on the wallet
        # prevents lost updates; the LLM call happens after commit so the
        # lock is never held during a network request.
        with transaction.atomic():
            Records.objects.create(
                user=user,
                raw_label=result["raw_label"],
                semantic_concept=result["semantic_concept"],
                amount=result["amount"],
                spent_at=result["spent_at"],
            )

            wallet = self._locked_wallet(user)
            wallet.balance -= result["amount"]
            wallet.save()

        currency_code = self._get_user_currency(user)

        event_data = {
            "event": "log_expense",
            "item": result["raw_label"],
            "amount": str(result["amount"]),
            "currency": currency_code,
            "spent_at": result["spent_at"].isoformat(),
        }

        reply_text = self._safe_reply(
            generate_log_expense_response,
            f"Noted: {result['raw_label']} {result['amount']} {currency_code}.",
            user_message,
            event_data,
        )

        ChatLogs.objects.create(
            user=user,
            user_prompt=user_message,
            ai_response=reply_text,
        )

        return Response(
            {
                "reply": reply_text,
                "remaining_balance": str(wallet.balance),
                "currency": currency_code,
            },
            status=status.HTTP_200_OK,
        )

    def handle_add_money(self, user, user_message):
        extracted = add_money_extractor(user_message)
        amount = extracted.get("amount")

        amount = parse_positive_amount(amount)

        if amount is None:
            event_data = {
                "event": "add_money_incomplete",
                "missing_fields": ["amount"],
            }
            reply_text = generate_log_expense_response(user_message, event_data)

            ChatLogs.objects.create(
                user=user,
                user_prompt=user_message,
                ai_response=reply_text,
            )

            return Response({"reply": reply_text}, status=status.HTTP_200_OK)

        with transaction.atomic():
            wallet = self._locked_wallet(user)
            wallet.balance += amount
            wallet.save()

        currency_code = self._get_user_currency(user)

        event_data = {
            "event": "add_money",
            "amount": str(amount),
            "currency": currency_code,
            "remaining_balance": str(wallet.balance),
        }

        reply_text = self._safe_reply(
            generate_log_expense_response,
            f"Added {amount} {currency_code}. Balance: {wallet.balance}.",
            user_message,
            event_data,
        )

        ChatLogs.objects.create(
            user=user,
            user_prompt=user_message,
            ai_response=reply_text,
        )

        return Response(
            {
                "reply": reply_text,
                "remaining_balance": str(wallet.balance),
                "currency": currency_code,
            },
            status=status.HTTP_200_OK,
        )

    def handle_query(self, user, user_message):
        reply_text = answer_query(
            user=user,
            user_message=user_message,
            currency=self._get_user_currency(user),
            today=user_today(user),
        )

        ChatLogs.objects.create(
            user=user,
            user_prompt=user_message,
            ai_response=reply_text,
        )
        return Response({"reply": reply_text}, status=status.HTTP_200_OK)

    def handle_chitchat(self, user, user_message): 
        reply_text = generate_chitchat_response(user_message) 
        
        ChatLogs.objects.create( user=user, user_prompt=user_message, ai_response=reply_text ) 
        return Response( {"reply": reply_text}, status=status.HTTP_200_OK )

    def handle_greeting(self, user, user_message):
        reply_text = generate_greeting_response(user_message)
        ChatLogs.objects.create(
            user=user,
            user_prompt=user_message,
            ai_response=reply_text,
        )
        return Response({"reply": reply_text}, status=status.HTTP_200_OK)

