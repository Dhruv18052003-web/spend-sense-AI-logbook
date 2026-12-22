import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from chat.models import ChatLogs
from semantic.models import semanticConcept
from users.currency import get_user_currency
from users.models import Wallet

from .models import Records
from .notes import describe_delete, describe_edit
from .serializers import RecordSerializer

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def _int_param(request, name, default, minimum, maximum=None):
    try:
        value = int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default
    value = max(minimum, value)
    return min(value, maximum) if maximum else value


def _snapshot(record):
    return {
        "raw_label": record.raw_label,
        "amount": record.amount,
        "spent_at": record.spent_at,
        "semantic_concept": record.semantic_concept.semantic_id,
    }


def _add_chat_note(user, note):
    """Append an app-written line to the chat history (no user message)."""
    ChatLogs.objects.create(user=user, user_prompt="", ai_response=note)


def _wallet_payload(user, wallet):
    return {"remaining_balance": str(wallet.balance), "currency": get_user_currency(user)}


class _RecordsBase(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "records"


class RecordListView(_RecordsBase):
    """GET /api/records/?limit=50&offset=0  -> the user's expenses, newest first."""

    def get(self, request):
        limit = _int_param(request, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
        offset = _int_param(request, "offset", 0, 0)

        qs = Records.objects.filter(user=request.user).select_related("semantic_concept")
        total = qs.count()
        page = qs.order_by("-spent_at", "-id")[offset : offset + limit]

        wallet, _ = Wallet.objects.get_or_create(user=request.user)
        return Response(
            {
                "count": total,
                "results": RecordSerializer(page, many=True, context={"request": request}).data,
                **_wallet_payload(request.user, wallet),
            }
        )


class RecordDetailView(_RecordsBase):
    """
    PATCH  /api/records/<id>/  change item, amount, date or category
    DELETE /api/records/<id>/  remove the expense

    The wallet is corrected in the same transaction: raising an amount by 10
    lowers the balance by 10, deleting an expense gives its amount back.
    Only the owner's expenses are reachable (others return 404).
    """

    def _locked_record(self, request, pk):
        return get_object_or_404(
            Records.objects.select_for_update(of=("self",)).select_related("semantic_concept"),
            pk=pk,
            user=request.user,
        )

    def patch(self, request, pk):
        with transaction.atomic():
            record = self._locked_record(request, pk)
            old = _snapshot(record)
            old_amount = record.amount

            serializer = RecordSerializer(
                record, data=request.data, partial=True, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            record = serializer.save()

            wallet, _ = Wallet.objects.select_for_update().get_or_create(user=request.user)
            wallet.balance -= record.amount - old_amount
            wallet.save()

            payload = _wallet_payload(request.user, wallet)
            note = describe_edit(old, _snapshot(record), payload["currency"], payload["remaining_balance"])
            if note:
                _add_chat_note(request.user, note)

        logger.info("record_updated user_id=%s record_id=%s", request.user.pk, record.pk)
        return Response(
            {
                "record": RecordSerializer(record, context={"request": request}).data,
                "note": note,
                **payload,
            }
        )

    def delete(self, request, pk):
        with transaction.atomic():
            record = self._locked_record(request, pk)
            wallet, _ = Wallet.objects.select_for_update().get_or_create(user=request.user)
            wallet.balance += record.amount
            wallet.save()

            payload = _wallet_payload(request.user, wallet)
            note = describe_delete(record.raw_label, record.amount, payload["currency"], payload["remaining_balance"])
            _add_chat_note(request.user, note)
            record.delete()

        logger.info("record_deleted user_id=%s record_id=%s", request.user.pk, pk)
        return Response({"note": note, **payload}, status=status.HTTP_200_OK)


class CategoryListView(_RecordsBase):
    """GET /api/records/categories/ -> categories to choose from when editing."""

    def get(self, request):
        rows = semanticConcept.objects.order_by("semantic_id").values("semantic_id", "description")
        return Response({"results": list(rows)})
