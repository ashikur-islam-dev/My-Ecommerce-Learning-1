from django.core.management.base import BaseCommand

from apps.growth.services import process_referral_rewards


class Command(BaseCommand):
    help = "Process eligible RONGORA referral rewards."

    def handle(self, *args, **options):
        result = process_referral_rewards()
        self.stdout.write(
            self.style.SUCCESS(
                f"Referral rewards processed: {result['processed']}; "
                f"skipped: {result['skipped']}."
            )
        )
