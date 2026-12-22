import logging
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Sum
from records.models import Records
from openai import OpenAIError
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from users.models import Wallet
from users.timezones import user_today

from chat.add_money_extractor import add_money_extractor
from chat.intent_classifier import classify_intent
from chat.models import ChatLogs
from chat.query_extractor import extract_query
from chat.query_response_generator import generate_query_response
from chat.response_generator import generate_log_expense_response
from chat.semantic_resolver import resolve_semantic
from chat.services.expense_pipeline import parse_positive_amount, process_expense_message
from chat.chitchat_response import generate_chitchat_response
from chat.gretting_response import generate_greeting_response
from chat.query_scope_agent import classify_query_scope
from chat.semantic_expansion_agent import expand_semantic_scope

logger = logging.getLogger(__name__)


class ChatView(APIView):
    permission_classes = [IsAuthenticated]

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

    def resolve_time_range(self, time_range: dict, today: date | None = None):
        today = today or date.today()

        if not time_range:
            return None, None

        range_type = time_range.get("type")
        value = time_range.get("value")

        if range_type == "today":
            return today, today

        if range_type == "yesterday":
            y = today - timedelta(days=1)
            return y, y

        if range_type == "this_month":
            start = today.replace(day=1)
            return start, today

        if range_type == "last_month":
            first_this_month = today.replace(day=1)
            last_month_end = first_this_month - timedelta(days=1)
            last_month_start = last_month_end.replace(day=1)
            return last_month_start, last_month_end

        if range_type == "last_n_days" and value:
            start = today - timedelta(days=value)
            return start, today

        return None, None
    
    def apply_semantic_filter(qs, user, user_message, semantic):
        resolved_concept = resolve_semantic(user, semantic)
        scope = classify_query_scope(user_message, semantic)

        if scope == "specific":
            return qs.filter(semantic_concept=resolved_concept)

        expanded_ids = expand_semantic_scope(resolved_concept.semantic_id)

        return qs.filter(
            semantic_concept__semantic_id__in=expanded_ids
        )


    def handle_query(self, user, user_message):

        logger.debug("query_flow start user_message: %s", user_message)

        # 1) Extract structured query info using LLM
        today = user_today(user)
        query = extract_query(user_message, today=today)
        logger.debug("extracted_query: %s", query)

        query_type = query.get("query_type")
        metric = query.get("metric")
        semantic = query.get("semantic_concept")
        time_range = query.get("time_range")

        logger.debug(
            "extracted_fields: %s",
            {
                "query_type": query_type,
                "metric": metric,
                "semantic": semantic,
                "time_range": time_range,
            },
        )

        # 2) Validate minimum required fields
        if not query_type or not metric or not time_range:
            logger.warning("query validation failed (missing type/metric/time_range) -> query_unsupported")
            reply_text = generate_query_response(
                user_message,
                {"event": "query_unsupported"}
            )

            ChatLogs.objects.create(
                user=user,
                user_prompt=user_message,
                ai_response=reply_text,
            )

            return Response({"reply": reply_text})

        # 3) Resolve time range
        start_date, end_date = self.resolve_time_range(time_range, today=today)
        logger.debug("time_range_resolved: %s to %s", start_date, end_date)

        # 4) Base queryset (user + date filter)
        qs = Records.objects.filter(user=user)

        if start_date and end_date:
            qs = qs.filter(spent_at__range=(start_date, end_date))

        # 5) Apply semantic filtering if present
        if semantic:
            try:
                resolved_concept = resolve_semantic(user, semantic)
                logger.debug("resolved_semantic: %s", resolved_concept.semantic_id)

                scope = classify_query_scope(user_message, resolved_concept.semantic_id)
                logger.debug("query scope: %s", scope)

                if scope == "specific":
                    qs = qs.filter(semantic_concept=resolved_concept)

                elif scope == "broad":
                    expanded_ids = expand_semantic_scope(
                        resolved_concept.semantic_id
                    )
                    logger.debug("expanded_ids: %s", expanded_ids)

                    qs = qs.filter(
                        semantic_concept__semantic_id__in=expanded_ids
                    )

            except Exception:
                logger.exception("semantic filtering failed -> query_unsupported")
                reply_text = generate_query_response(
                    user_message,
                    {"event": "query_unsupported"}
                )

                ChatLogs.objects.create(
                    user=user,
                    user_prompt=user_message,
                    ai_response=reply_text,
                )

                return Response({"reply": reply_text})

        # 6) Execute query logic
        if query_type == "aggregate" and metric == "total_spent":
            total = qs.aggregate(total=Sum("amount"))["total"] or 0
            logger.debug("branch=aggregate total: %s", total)

            event_data = {
                "event": "query_result",
                "query_type": "aggregate",
                "metric": "total_spent",
                "amount": float(total),
                "currency": "INR",
                "semantic_concept": semantic,
                "time_range": time_range,
            }

        elif query_type == "list":
            records = qs.order_by("-spent_at")

            event_data = {
                "event": "query_result",
                "query_type": "list",
                "records": [
                    {
                        "item": r.raw_label,
                        "amount": float(r.amount),
                        "spent_at": r.spent_at.isoformat(),
                        "semantic_concept": r.semantic_concept.semantic_id,
                    }
                    for r in records
                ],
                "semantic_concept": semantic,
                "time_range": time_range,
            }

        elif query_type == "boolean" and metric == "spent_any":
            exists = qs.exists()
            logger.debug("branch=boolean exists: %s", exists)

            event_data = {
                "event": "query_result",
                "query_type": "boolean",
                "metric": "spent_any",
                "result": exists,
                "semantic_concept": semantic,
                "time_range": time_range,
            }

        else:
            event_data = {"event": "query_unsupported"}
            logger.warning("unsupported query_type/metric: %s/%s", query_type, metric)

        logger.debug("event_data: %s", event_data)

        # 7) Generate natural language reply
        reply_text = generate_query_response(user_message, event_data)

        # 8) Save ChatLog
        ChatLogs.objects.create(
            user=user,
            user_prompt=user_message,
            ai_response=reply_text,
        )

        # 9) Return response
        logger.debug("reply: %s", reply_text)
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

