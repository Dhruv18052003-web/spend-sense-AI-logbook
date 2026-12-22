from django.shortcuts import render
from .serializers import UserRegistrationSerializer
from rest_framework.generics import CreateAPIView
from django.contrib.auth.models import User
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.response import Response
from rest_framework import status
from .serializers import LogoutSerializer, TimezoneSerializer
from .models import UserProfile
from .timezones import get_user_timezone
# Create your views here.

class UserCreateAPIView(CreateAPIView):
    permission_classes = [AllowAny]  # registration must be public
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"
    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import LogoutSerializer, TimezoneSerializer
from .models import UserProfile
from .timezones import get_user_timezone


class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)

        if serializer.is_valid():
            try:
                refresh_token = serializer.validated_data['refresh']
                token = RefreshToken(refresh_token)
                token.blacklist()

                return Response(
                    {"message": "Logged out successfully"},
                    status=status.HTTP_205_RESET_CONTENT
                )
            except Exception:
                return Response(
                    {"error": "Invalid refresh token"},
                    status=status.HTTP_400_BAD_REQUEST
                )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class LoginAPIView(TokenObtainPairView):
    """JWT login with a brute-force limit (scope "login")."""
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class UserTimezoneAPIView(APIView):
    """
    GET   /api/users/timezone/  -> {"timezone": "Europe/Rome", "is_default": false}
    PATCH /api/users/timezone/  body {"timezone": "Europe/Rome"}

    "Today", "yesterday" and "last month" in chat are worked out in this zone.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = getattr(request.user, "profile", None)
        saved = bool(profile and profile.timezone)
        return Response(
            {"timezone": get_user_timezone(request.user).key, "is_default": not saved}
        )

    def patch(self, request):
        profile = getattr(request.user, "profile", None)
        if profile is None:
            return Response(
                {"error": "No profile found for this user."},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = TimezoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile.timezone = serializer.validated_data["timezone"]
        profile.save(update_fields=["timezone"])
        return Response({"timezone": profile.timezone, "is_default": False})
