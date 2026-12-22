from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from semantic.models import semanticConcept
from users.models import UserProfile, Wallet
from users.timezones import user_today

from records.models import Records

URL = "/api/records/"


class RecordApiTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("u", password="pw12345678")
        self.other = User.objects.create_user("o", password="pw12345678")
        UserProfile.objects.create(user=self.user, currency="EUR", timezone="UTC")
        self.wallet = Wallet.objects.create(user=self.user, balance=Decimal("1000.00"))
        Wallet.objects.create(user=self.other, balance=Decimal("500.00"))
        self.food = semanticConcept.objects.create(semantic_id="t_food", description="Food")
        self.transport = semanticConcept.objects.create(semantic_id="t_transport", description="Transport")
        self.today = user_today(self.user)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def make(self, label="coffee", amount="50", concept=None, day=None, user=None):
        return Records.objects.create(
            user=user or self.user, raw_label=label, semantic_concept=concept or self.food,
            amount=Decimal(amount), spent_at=day or self.today,
        )

    def balance(self, user=None):
        return Wallet.objects.get(user=user or self.user).balance


class RecordListTests(RecordApiTestCase):
    def test_requires_login(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_lists_only_own_records_newest_first_with_wallet(self):
        old = self.make("old", day=self.today - timedelta(days=5))
        new = self.make("new")
        self.make("secret", user=self.other)
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r["id"] for r in resp.data["results"]], [new.id, old.id])
        self.assertEqual(resp.data["count"], 2)
        self.assertEqual(resp.data["remaining_balance"], "1000.00")
        self.assertEqual(resp.data["currency"], "EUR")
        first = resp.data["results"][0]
        self.assertEqual((first["raw_label"], first["semantic_concept"], first["amount"]), ("new", "t_food", "50.00"))

    def test_pagination_and_bad_params(self):
        for i in range(5):
            self.make(f"r{i}")
        resp = self.client.get(URL, {"limit": 2, "offset": 1})
        self.assertEqual(len(resp.data["results"]), 2)
        self.assertEqual(resp.data["count"], 5)
        for params in ({"limit": "abc"}, {"limit": 0}, {"limit": 99999}, {"offset": -4}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(URL, params).status_code, 200)

    def test_categories(self):
        resp = self.client.get(URL + "categories/")
        ids = [c["semantic_id"] for c in resp.data["results"]]
        self.assertIn("t_food", ids)
        self.assertEqual(ids, sorted(ids))


class RecordUpdateTests(RecordApiTestCase):
    def patch(self, record, data, client=None):
        return (client or self.client).patch(f"{URL}{record.id}/", data, format="json")

    def test_requires_login(self):
        r = self.make()
        self.assertEqual(self.patch(r, {"amount": "60"}, client=APIClient()).status_code, 401)

    def test_raising_amount_lowers_balance_by_the_difference(self):
        r = self.make(amount="50")
        resp = self.patch(r, {"amount": "60"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["record"]["amount"], "60.00")
        self.assertEqual(resp.data["remaining_balance"], "990.00")
        self.assertEqual(self.balance(), Decimal("990.00"))

    def test_lowering_amount_raises_balance(self):
        r = self.make(amount="50")
        self.patch(r, {"amount": "20.50"})
        self.assertEqual(self.balance(), Decimal("1029.50"))

    def test_editing_other_fields_does_not_touch_balance(self):
        r = self.make(amount="50")
        yesterday = self.today - timedelta(days=1)
        resp = self.patch(r, {"raw_label": "  Latte  ", "semantic_concept": "t_transport",
                              "spent_at": yesterday.isoformat()})
        self.assertEqual(resp.status_code, 200)
        r.refresh_from_db()
        self.assertEqual((r.raw_label, r.semantic_concept.semantic_id, r.spent_at, r.amount),
                         ("latte", "t_transport", yesterday, Decimal("50.00")))
        self.assertEqual(self.balance(), Decimal("1000.00"))

    def test_invalid_input_is_rejected_and_nothing_changes(self):
        r = self.make(amount="50")
        cases = {
            "negative amount": {"amount": "-5"},
            "zero amount": {"amount": "0"},
            "text amount": {"amount": "abc"},
            "too many digits": {"amount": "123456789012"},
            "blank item": {"raw_label": "   "},
            "unknown category": {"semantic_concept": "nope"},
            "future date": {"spent_at": (self.today + timedelta(days=1)).isoformat()},
            "bad date": {"spent_at": "14-06"},
        }
        for name, data in cases.items():
            with self.subTest(name):
                self.assertEqual(self.patch(r, data).status_code, 400)
        r.refresh_from_db()
        self.assertEqual((r.raw_label, r.amount), ("coffee", Decimal("50.00")))
        self.assertEqual(self.balance(), Decimal("1000.00"))

    def test_valid_amount_with_invalid_other_field_changes_nothing(self):
        r = self.make(amount="50")
        resp = self.patch(r, {"amount": "70", "semantic_concept": "nope"})
        self.assertEqual(resp.status_code, 400)
        r.refresh_from_db()
        self.assertEqual(r.amount, Decimal("50.00"))
        self.assertEqual(self.balance(), Decimal("1000.00"))

    def test_cannot_edit_someone_elses_record(self):
        theirs = self.make(user=self.other, amount="50")
        self.assertEqual(self.patch(theirs, {"amount": "1"}).status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.amount, Decimal("50.00"))
        self.assertEqual(self.balance(self.other), Decimal("500.00"))

    def test_unknown_id_is_404(self):
        self.assertEqual(self.client.patch(f"{URL}999999/", {"amount": "1"}, format="json").status_code, 404)

    def test_empty_patch_changes_nothing(self):
        r = self.make()
        self.assertEqual(self.patch(r, {}).status_code, 200)
        self.assertEqual(self.balance(), Decimal("1000.00"))

    def test_read_only_fields_are_ignored(self):
        r = self.make()
        self.patch(r, {"id": 12345, "created_at": "2000-01-01T00:00:00Z", "user": self.other.id})
        r.refresh_from_db()
        self.assertNotEqual(r.id, 12345)
        self.assertEqual(r.user, self.user)


class RecordDeleteTests(RecordApiTestCase):
    def test_requires_login(self):
        r = self.make()
        self.assertEqual(APIClient().delete(f"{URL}{r.id}/").status_code, 401)

    def test_delete_returns_the_money(self):
        r = self.make(amount="50")
        resp = self.client.delete(f"{URL}{r.id}/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["remaining_balance"], "1050.00")
        self.assertFalse(Records.objects.filter(pk=r.pk).exists())
        self.assertEqual(self.balance(), Decimal("1050.00"))

    def test_deleting_twice_does_not_refund_twice(self):
        r = self.make(amount="50")
        self.client.delete(f"{URL}{r.id}/")
        self.assertEqual(self.client.delete(f"{URL}{r.id}/").status_code, 404)
        self.assertEqual(self.balance(), Decimal("1050.00"))

    def test_cannot_delete_someone_elses_record(self):
        theirs = self.make(user=self.other, amount="50")
        self.assertEqual(self.client.delete(f"{URL}{theirs.id}/").status_code, 404)
        self.assertTrue(Records.objects.filter(pk=theirs.pk).exists())
        self.assertEqual(self.balance(self.other), Decimal("500.00"))


class ChatNoteTests(RecordApiTestCase):
    def notes(self):
        from chat.models import ChatLogs

        return list(ChatLogs.objects.filter(user=self.user, user_prompt="").values_list("ai_response", flat=True))

    def test_edit_adds_a_note_and_returns_it(self):
        r = self.make(label="coffee", amount="50")
        resp = self.client.patch(f"{URL}{r.id}/", {"amount": "100"}, format="json")
        expected = 'Edited "coffee": amount EUR 50.00 → EUR 100.00. Balance: EUR 950.00.'
        self.assertEqual(resp.data["note"], expected)
        self.assertEqual(self.notes(), [expected])

    def test_note_lists_every_changed_field(self):
        r = self.make(label="coffee", amount="50")
        resp = self.client.patch(f"{URL}{r.id}/", {"raw_label": "Latte", "semantic_concept": "t_transport"}, format="json")
        self.assertIn('item "coffee" → "latte"', resp.data["note"])
        self.assertIn("category t_food → t_transport", resp.data["note"])
        self.assertNotIn("amount", resp.data["note"])

    def test_no_note_when_nothing_changed(self):
        from chat.models import ChatLogs

        r = self.make(amount="50")
        resp = self.client.patch(f"{URL}{r.id}/", {"amount": "50", "raw_label": "coffee"}, format="json")
        self.assertIsNone(resp.data["note"])
        self.assertEqual(self.client.patch(f"{URL}{r.id}/", {}, format="json").data["note"], None)
        self.assertFalse(ChatLogs.objects.exists())

    def test_failed_edit_adds_no_note(self):
        from chat.models import ChatLogs

        r = self.make()
        self.client.patch(f"{URL}{r.id}/", {"amount": "-1"}, format="json")
        self.assertFalse(ChatLogs.objects.exists())

    def test_delete_adds_a_note(self):
        r = self.make(label="coffee", amount="50")
        resp = self.client.delete(f"{URL}{r.id}/")
        expected = 'Deleted "coffee" (EUR 50.00). Balance: EUR 1050.00.'
        self.assertEqual(resp.data["note"], expected)
        self.assertEqual(self.notes(), [expected])

    def test_notes_show_in_chat_history_without_an_empty_user_bubble(self):
        from chat.models import ChatLogs

        ChatLogs.objects.create(user=self.user, user_prompt="Coffee 50", ai_response="Noted: Coffee 50.")
        r = self.make(amount="50")
        self.client.patch(f"{URL}{r.id}/", {"amount": "100"}, format="json")
        history = self.client.get("/api/chat/intent-test/").data["messages"]
        self.assertEqual([m["role"] for m in history], ["user", "assistant", "assistant"])
        self.assertTrue(history[-1]["content"].startswith('Edited "coffee"'))
        self.assertTrue(all(m["content"] for m in history))

    def test_other_users_do_not_see_my_notes(self):
        r = self.make(amount="50")
        self.client.patch(f"{URL}{r.id}/", {"amount": "100"}, format="json")
        other = APIClient()
        other.force_authenticate(self.other)
        self.assertEqual(other.get("/api/chat/intent-test/").data["messages"], [])
