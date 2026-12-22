from datetime import date, datetime, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from users.models import UserProfile
from users.timezones import get_user_timezone, is_valid_timezone, user_today

REGISTER = {
    "first_name": "A", "last_name": "B", "username": "ab", "password": "pw12345678",
    "currency": "EUR", "amount": "100.00",
}


class IsValidTimezoneTests(SimpleTestCase):
    def test_values(self):
        self.assertTrue(is_valid_timezone("Europe/Rome"))
        self.assertTrue(is_valid_timezone("UTC"))
        for bad in ("", "  ", None, "Mars/Phobos", "../etc/passwd", 5):
            with self.subTest(bad=bad):
                self.assertFalse(is_valid_timezone(bad))


class UserTodayTests(TestCase):
    def make_user(self, tz):
        user = User.objects.create_user("u", password="pw12345678")
        UserProfile.objects.create(user=user, currency="EUR", timezone=tz)
        return user

    def test_uses_profile_timezone(self):
        user = self.make_user("Pacific/Kiritimati")  # UTC+14
        self.assertEqual(get_user_timezone(user).key, "Pacific/Kiritimati")

    def test_blank_or_invalid_falls_back_to_server_default(self):
        with self.settings(TIME_ZONE="Asia/Kolkata"):
            self.assertEqual(get_user_timezone(self.make_user("")).key, "Asia/Kolkata")
        UserProfile.objects.update(timezone="Nope/Nope")
        user = User.objects.get(username="u")
        with self.settings(TIME_ZONE="Asia/Kolkata"):
            self.assertEqual(get_user_timezone(user).key, "Asia/Kolkata")

    def test_user_without_profile_uses_server_default(self):
        user = User.objects.create_user("np", password="pw12345678")
        with self.settings(TIME_ZONE="Europe/Rome"):
            self.assertEqual(get_user_timezone(user).key, "Europe/Rome")

    def test_today_differs_by_zone_at_the_same_instant(self):
        instant = datetime(2025, 6, 14, 20, 0, tzinfo=dt_timezone.utc)  # 14 Jun 20:00 UTC
        kiritimati = self.make_user("Pacific/Kiritimati")  # already 15 Jun
        with patch("users.timezones.datetime") as dt:
            dt.now.side_effect = lambda tz: instant.astimezone(tz)
            self.assertEqual(user_today(kiritimati), date(2025, 6, 15))
            UserProfile.objects.update(timezone="America/Los_Angeles")
            user = User.objects.get(username="u")
            self.assertEqual(user_today(user), date(2025, 6, 14))


class RegistrationTimezoneTests(TestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache

    def post(self, **extra):
        return APIClient().post("/api/users/register/", {**REGISTER, **extra}, format="json")

    def test_saves_valid_timezone(self):
        self.assertEqual(self.post(timezone="Europe/Rome").status_code, 201)
        self.assertEqual(UserProfile.objects.get().timezone, "Europe/Rome")

    def test_timezone_is_optional(self):
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(UserProfile.objects.get().timezone, "")

    def test_rejects_unknown_timezone(self):
        resp = self.post(timezone="Mars/Phobos")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("timezone", resp.data)
        self.assertEqual(User.objects.count(), 0)


class ThrottleTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_register_is_rate_limited(self):
        from rest_framework.throttling import ScopedRateThrottle

        rates = {"register": "2/min", "login": "10/min", "chat": "30/min"}
        with patch.object(ScopedRateThrottle, "THROTTLE_RATES", rates):
            codes = [
                APIClient().post("/api/users/register/", {**REGISTER, "username": f"u{i}"}, format="json").status_code
                for i in range(3)
            ]
        self.assertEqual(codes, [201, 201, 429])

    def test_login_is_rate_limited_and_still_works(self):
        from rest_framework.throttling import ScopedRateThrottle

        User.objects.create_user("ab", password="pw12345678")
        rates = {"register": "10/hour", "login": "2/min", "chat": "30/min"}
        with patch.object(ScopedRateThrottle, "THROTTLE_RATES", rates):
            codes = [
                APIClient().post("/api/auth/login/", {"username": "ab", "password": "pw12345678"}, format="json").status_code
                for _ in range(3)
            ]
        self.assertEqual(codes, [200, 200, 429])

    def test_chat_is_rate_limited_per_user(self):
        from rest_framework.throttling import ScopedRateThrottle

        rates = {"register": "10/hour", "login": "10/min", "chat": "2/min"}
        a = User.objects.create_user("a", password="pw12345678")
        b = User.objects.create_user("b", password="pw12345678")
        ca, cb = APIClient(), APIClient()
        ca.force_authenticate(a)
        cb.force_authenticate(b)
        with patch.object(ScopedRateThrottle, "THROTTLE_RATES", rates), \
             patch("chat.views.classify_intent", return_value={"intent": "chitchat"}), \
             patch("chat.views.generate_chitchat_response", return_value="ok"):
            codes_a = [ca.post("/api/chat/intent-test/", {"message": "x"}, format="json").status_code for _ in range(3)]
            code_b = cb.post("/api/chat/intent-test/", {"message": "x"}, format="json").status_code
        self.assertEqual(codes_a, [200, 200, 429])
        self.assertEqual(code_b, 200)
