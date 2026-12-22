from decimal import Decimal

from rest_framework import serializers
from semantic.models import semanticConcept
from users.timezones import user_today

from .models import Records


class RecordSerializer(serializers.ModelSerializer):
    # Shown and accepted as the category id, e.g. "food_groceries".
    semantic_concept = serializers.SlugRelatedField(
        slug_field="semantic_id",
        queryset=semanticConcept.objects.all(),
        error_messages={"does_not_exist": "Unknown category."},
    )
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01")
    )
    raw_label = serializers.CharField(max_length=255)

    class Meta:
        model = Records
        fields = ["id", "raw_label", "semantic_concept", "amount", "spent_at", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_raw_label(self, value):
        value = value.strip().lower()
        if not value:
            raise serializers.ValidationError("Item cannot be empty.")
        return value

    def validate_spent_at(self, value):
        user = self.context["request"].user
        if value > user_today(user):
            raise serializers.ValidationError("Date cannot be in the future.")
        return value
