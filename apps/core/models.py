from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteSetting(BaseModel):
    commission_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=5.00,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
    )

    payout_hold_hours = models.PositiveIntegerField(
        default=36,
    )

    return_window_days = models.PositiveIntegerField(
        default=7,
    )

    monthly_statement_day = models.PositiveSmallIntegerField(
        default=1,
    )

    def __str__(self):
        return "RONGORA Site Settings"

