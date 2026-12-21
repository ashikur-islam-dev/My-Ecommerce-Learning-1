from celery import shared_task

from apps.growth.services import process_referral_rewards


@shared_task(
    name="apps.growth.tasks.process_referral_rewards_task",
    ignore_result=False,
)
def process_referral_rewards_task():
    """
    Process eligible referral rewards.

    The service function remains the single source of business logic.
    """
    return process_referral_rewards()
