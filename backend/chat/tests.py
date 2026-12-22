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


class SemanticResolverTests(TestCase):
    def resolve(self, llm_output):
        from types import SimpleNamespace
        from chat import semantic_resolver

        fake = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=llm_output))]
        )
        with patch.object(semantic_resolver.client.chat.completions, "create", return_value=fake):
            return semantic_resolver.resolve_semantic(None, "chai")

    def test_miscellaneous_exists_after_migrations(self):
        self.assertTrue(semanticConcept.objects.filter(semantic_id="miscellaneous").exists())

    def test_match_existing(self):
        semanticConcept.objects.create(semantic_id="t_beverages", description="d")
        out = self.resolve('{"action": "match", "semantic_id": "t_beverages"}')
        self.assertEqual(out.semantic_id, "t_beverages")

    def test_match_unknown_id_falls_back(self):
        out = self.resolve('{"action": "match", "semantic_id": "does_not_exist"}')
        self.assertEqual(out.semantic_id, "miscellaneous")

    def test_bad_json_falls_back(self):
        self.assertEqual(self.resolve("not json").semantic_id, "miscellaneous")

    def test_non_object_json_falls_back(self):
        self.assertEqual(self.resolve("[1, 2]").semantic_id, "miscellaneous")

    def test_unknown_action_falls_back(self):
        self.assertEqual(self.resolve('{"action": "wat"}').semantic_id, "miscellaneous")

    def test_create_new_concept(self):
        out = self.resolve('{"action": "create", "semantic_id": "pet_care", "description": "Pets"}')
        self.assertEqual((out.semantic_id, out.description), ("pet_care", "Pets"))

    def test_create_without_description_does_not_crash(self):
        out = self.resolve('{"action": "create", "semantic_id": "pet_care", "description": null}')
        self.assertEqual(out.description, "")

    def test_create_with_invalid_id_falls_back(self):
        for bad in ("Pet Care", "", "x" * 200, None):
            with self.subTest(bad=bad):
                import json
                out = self.resolve(json.dumps({"action": "create", "semantic_id": bad, "description": "d"}))
                self.assertEqual(out.semantic_id, "miscellaneous")


class LoggingTests(SimpleTestCase):
    def test_no_print_statements_in_app_code(self):
        import pathlib
        import re

        root = pathlib.Path(__file__).resolve().parent
        offenders = [
            str(p.relative_to(root))
            for p in root.rglob("*.py")
            if "migrations" not in p.parts and p.name != "tests.py"
            and re.search(r"^\s*print\(", p.read_text(encoding="utf-8"), re.M)
        ]
        self.assertEqual(offenders, [])

    def test_fallback_logs_a_warning(self):
        from chat import semantic_resolver  # noqa: F401

        with self.assertLogs("chat.intent_classifier", level="WARNING") as cm:
            from types import SimpleNamespace
            from chat import intent_classifier

            fake = SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="garbage"))]
            )
            with patch.object(intent_classifier.client.chat.completions, "create", return_value=fake):
                out = intent_classifier.classify_intent("hi")
        self.assertEqual(out, {"intent": "query_analysis"})
        self.assertIn("parse_failed", cm.output[0])


class UserLocalDateTests(TestCase):
    def test_resolve_time_range_uses_given_today(self):
        from chat.views import ChatView

        view = ChatView()
        today = date(2025, 3, 1)
        self.assertEqual(view.resolve_time_range({"type": "today"}, today=today), (today, today))
        self.assertEqual(
            view.resolve_time_range({"type": "last_month"}, today=today),
            (date(2025, 2, 1), date(2025, 2, 28)),
        )

    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    def test_pipeline_passes_user_local_today(self, extract, resolve):
        from users.models import UserProfile

        user = User.objects.create_user("u", password="pw12345678")
        UserProfile.objects.create(user=user, currency="EUR", timezone="Pacific/Kiritimati")
        resolve.return_value = semanticConcept.objects.create(semantic_id="t_x", description="d")
        extract.return_value = {"raw_label": "tea", "amount": 5, "spent_at": None}
        with patch(f"{PIPELINE}.user_today", return_value=date(2030, 1, 2)):
            result = process_expense_message(user, "tea 5")
        self.assertEqual(extract.call_args.kwargs["today"], date(2030, 1, 2))
        self.assertEqual(result["spent_at"], date(2030, 1, 2))


class OpenAIFailureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="pw12345678")
        Wallet.objects.create(user=self.user, balance=Decimal("1000.00"))
        self.concept = semanticConcept.objects.create(semantic_id="t_beverages", description="d")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    @staticmethod
    def api_error():
        import httpx
        from openai import APIConnectionError

        return APIConnectionError(request=httpx.Request("POST", "http://example.test"))

    def post(self, message="x"):
        return self.client.post("/api/chat/intent-test/", {"message": message}, format="json")

    def test_shared_client_has_timeout_and_retries(self):
        from django.conf import settings

        from chat.llm import client

        self.assertEqual(client.timeout, settings.OPENAI_TIMEOUT_SECONDS)
        self.assertEqual(client.max_retries, settings.OPENAI_MAX_RETRIES)

    def test_ai_down_before_any_write_returns_503(self):
        with patch(f"{VIEWS}.classify_intent", side_effect=self.api_error()):
            resp = self.post("chai 20")
        self.assertEqual(resp.status_code, 503)
        self.assertIn("temporarily unavailable", resp.data["error"])

    @patch(f"{PIPELINE}.resolve_semantic")
    @patch(f"{PIPELINE}.extract_expense")
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "log_expense"})
    def test_reply_failure_after_save_still_succeeds(self, _i, extract, resolve):
        resolve.return_value = self.concept
        extract.return_value = {"raw_label": "chai", "amount": 20, "spent_at": None}
        with patch(f"{VIEWS}.generate_log_expense_response", side_effect=self.api_error()):
            resp = self.post("chai 20")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["reply"], "Noted: chai 20.00 INR.")
        self.assertEqual(Records.objects.count(), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, Decimal("980.00"))

    @patch(f"{VIEWS}.add_money_extractor", return_value={"amount": 500.0})
    @patch(f"{VIEWS}.classify_intent", return_value={"intent": "add_money"})
    def test_add_money_reply_failure_falls_back(self, _i, _e):
        with patch(f"{VIEWS}.generate_log_expense_response", side_effect=self.api_error()):
            resp = self.post("salary 500")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["reply"], "Added 500.00 INR. Balance: 1500.00.")
