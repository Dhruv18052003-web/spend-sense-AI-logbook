from django.contrib.auth.models import User
from rest_framework import serializers
from decimal import Decimal

from .models import UserProfile, Wallet
from .timezones import is_valid_timezone


class UserRegistrationSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(write_only=True, max_length=150)
    last_name = serializers.CharField(write_only=True, max_length=150)
    password = serializers.CharField(write_only=True, min_length=8)
    currency = serializers.CharField(write_only=True, max_length=5)
    timezone = serializers.CharField(write_only=True, max_length=64, required=False, allow_blank=True)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        write_only=True
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "username",
            "password",
            "currency",
            "timezone",
            "amount",
        ]

    def create(self, validated_data):
        first_name = validated_data.pop("first_name")
        last_name = validated_data.pop("last_name")
        currency = validated_data.pop("currency")
        amount = validated_data.pop("amount")
        timezone = validated_data.pop("timezone", "").strip()

        user = User.objects.create_user(
            username=validated_data["username"],
            password=validated_data["password"],
            first_name=first_name,
            last_name=last_name,
        )

        UserProfile.objects.create(user=user, currency=currency, timezone=timezone)
        Wallet.objects.create(user=user, balance=amount)
        return user

    def validate_timezone(self, value):
        value = value.strip()
        if value and not is_valid_timezone(value):
            raise serializers.ValidationError(
                "Unknown time zone. Use an IANA name such as Europe/Rome."
            )
        return value

    def validate_currency(self, value):
        cleaned = value.strip().upper()
        if not cleaned.isalpha() or not (3 <= len(cleaned) <= 5):
            raise serializers.ValidationError(
                "Currency must be 3-5 alphabetic characters, for example USD."
            )
        return cleaned


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class TimezoneSerializer(serializers.Serializer):
    timezone = serializers.CharField(max_length=64)

    def validate_timezone(self, value):
        value = value.strip()
        if not is_valid_timezone(value):
            raise serializers.ValidationError(
                "Unknown time zone. Use an IANA name such as Europe/Rome."
            )
        return value
