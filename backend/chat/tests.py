from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from chat.expense_normalizer import normalize_expense
from chat.models import ChatLogs
from chat.services.expense_pipeline import parse_positive_amount, process_expense_message
from records.models import Records
from semantic.models import semanticConcept
from users.models import Wallet

PIPELINE = "chat.services.expense_pipeline"
VIEWS = "chat.views"


class ParsePositiveAmountTests(SimpleTestCase):
    def test_valid_values(self):
        self.assertEqual(parse_positive_amount(50), Decimal("50.00"))
        self.assertEqual(parse_positive_amount("12.5"), Decimal("12.50"))
        self.assertEqual(parse_positive_amount(0.1 + 0.2), Decimal("0.30"))

    def test_invalid_values(self):
        for value in (None, 0, -5, "abc", "nan", "inf", float("nan"), True, "0.001"):
            with self.subTest(value=value):
                self.assertIsNone(parse_positive_amount(value))


class NormalizeExpenseTests(SimpleTestCase):
    def test_none_spent_at_defaults_to_today(self):
        out = normalize_expense({"raw_label": "tea", "amount": 10, "spent_at": None})
        self.assertEqual(out["spent_at"], date.today())

    def test_valid_date_is_parsed(self):
        out = normalize_expense({"raw_label": "tea", "amount": 10, "spent_at": "2025-06-14"})
        self.assertEqual(out["spent_at"], date(2025, 6, 14))

    def test_malformed_date_falls_back_to_today(self):
        out = normalize_expense({"raw_label": "tea", "amount": 10, "spent_at": "14/06"})
        self.assertEqual(out["spent_at"], date.today())


class ExpensePipelineTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="pw12345678")

    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    def test_missing_amount_does_not_raise_or_call_resolver(self, extract, resolve):
        extract.return_value = {"raw_label": "coffee", "amount": None, "spent_at": None}
        result = process_expense_message(self.user, "bought coffee")
        self.assertEqual(result["raw_label"], "coffee")
        self.assertIsNone(result["amount"])
        resolve.assert_not_called()

    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    def test_negative_amount_is_treated_as_missing(self, extract, resolve):
        extract.return_value = {"raw_label": "tea", "amount": -20, "spent_at": None}
        result = process_expense_message(self.user, "tea -20")
        self.assertIsNone(result["amount"])
        resolve.assert_not_called()

    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    def test_valid_expense(self, extract, resolve):
        concept = semanticConcept.objects.create(semantic_id="t_beverages", description="d")
        resolve.return_value = concept
        extract.return_value = {"raw_label": " chai ", "amount": 20, "spent_at": None}
        result = process_expense_message(self.user, "chai 20")
        self.assertEqual(result["raw_label"], "chai")
        self.assertEqual(result["amount"], Decimal("20.00"))
        self.assertEqual(result["semantic_concept"], concept)


class ChatViewWalletTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="pw12345678")
        Wallet.objects.create(user=self.user, balance=Decimal("1000.00"))
        self.concept = semanticConcept.objects.create(semantic_id="t_beverages", description="d")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def post(self, message="x"):
        return self.client.post("/api/chat/intent-test/", {"message": message}, format="json")

    @patch(f"{VIEWS}.generate_log_expense_response", return_value="ok")
    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "log_expense"})
    def test_log_expense_updates_wallet_and_records(self, _i, extract, resolve, _r):
        resolve.return_value = self.concept
        extract.return_value = {"raw_label": "chai", "amount": 20, "spent_at": "2025-06-14"}
        resp = self.post("chai 20")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["remaining_balance"], "980.00")
        self.assertEqual(Wallet.objects.get(user=self.user).balance, Decimal("980.00"))
        rec = Records.objects.get()
        self.assertEqual((rec.raw_label, rec.amount, rec.spent_at), ("chai", Decimal("20.00"), date(2025, 6, 14)))
        self.assertEqual(ChatLogs.objects.count(), 1)

    @patch(f"{VIEWS}.generate_log_expense_response", return_value="how much?")
    @patch(f"{PIPELINE}.extract_expense")
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "log_expense"})
    def test_missing_amount_returns_200_and_leaves_wallet_untouched(self, _i, extract, gen):
        extract.return_value = {"raw_label": "coffee", "amount": None, "spent_at": None}
        resp = self.post("bought coffee")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {"reply": "how much?"})
        self.assertEqual(gen.call_args.args[1]["missing_fields"], ["amount"])
        self.assertEqual(Records.objects.count(), 0)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, Decimal("1000.00"))

    @patch(f"{VIEWS}.generate_log_expense_response", return_value="ask")
    @patch(f"{PIPELINE}.extract_expense")
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "log_expense"})
    def test_non_positive_expense_is_rejected(self, _i, extract, _g):
        extract.return_value = {"raw_label": "chai", "amount": -20, "spent_at": None}
        resp = self.post("chai -20")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Records.objects.count(), 0)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, Decimal("1000.00"))

    @patch(f"{VIEWS}.generate_log_expense_response", return_value="ok")
    @patch(f"{VIEWS}.add_money_extractor", return_value={"amount": 500.0})
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "add_money"})
    def test_add_money(self, _i, _e, _g):
        resp = self.post("salary 500")
        self.assertEqual(resp.data["remaining_balance"], "1500.00")

    @patch(f"{VIEWS}.generate_log_expense_response", return_value="ask")
    @patch(f"{VIEWS}.add_money_extractor", return_value={"amount": float("nan")})
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "add_money"})
    def test_add_money_rejects_nan(self, _i, _e, _g):
        resp = self.post("x")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, Decimal("1000.00"))


class ChatLogsModelTests(TestCase):
    def test_user_fk_cascades(self):
        user = User.objects.create_user("u", password="pw12345678")
        ChatLogs.objects.create(user=user, user_prompt="a", ai_response="b")
        user.delete()
        self.assertEqual(ChatLogs.objects.count(), 0)
