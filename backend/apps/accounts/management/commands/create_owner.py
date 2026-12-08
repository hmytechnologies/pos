import os
from getpass import getpass
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from rest_framework.exceptions import ValidationError

from apps.accounts import services
from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.accounts.serializers import UserCreateSerializer


class Command(BaseCommand):
    help = "Create the first owner. Password from POS_OWNER_PASSWORD or a prompt."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--username", required=True)
        parser.add_argument("--phone")

    def handle(self, *args: Any, **options: Any) -> None:
        if User.objects.filter(role=Role.OWNER).exists():
            raise CommandError("An owner already exists.")
        password = os.environ.get("POS_OWNER_PASSWORD") or getpass("Password: ")
        serializer = UserCreateSerializer(
            data={
                "username": options["username"],
                "phone": options["phone"] or "",
                "password": password,
                "role": Role.OWNER,
            }
        )
        try:
            serializer.is_valid(raise_exception=True)
            user = services.create_user(None, **serializer.validated_data)
        except ValidationError as exc:
            raise CommandError(str(exc.detail)) from exc
        self.stdout.write(f"Owner {user.username} created.")
