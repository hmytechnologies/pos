from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.registers.models import Register
from apps.store.services import default_branch


class Command(BaseCommand):
    help = "Add a till to the store's branch (the store runs 1-2 tills; TILL1 is seeded)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--code", required=True)
        parser.add_argument("--name", required=True)

    def handle(self, *args: Any, **options: Any) -> None:
        code, name = options["code"].strip().upper(), options["name"].strip()
        if not code or not name:
            raise CommandError("Give a code and a name.")
        if len(code) > 20 or len(name) > 100:
            raise CommandError("The code is at most 20 characters and the name at most 100.")
        if Register.objects.filter(code=code).exists():
            raise CommandError(f"A till with code {code} already exists.")
        Register.objects.create(branch=default_branch(), code=code, name=name)
        self.stdout.write(f"Till {code} ({name}) added.")
