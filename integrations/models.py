from django.db import models


class ProcessedCheckoutSession(models.Model):
    """
    Tracks Stripe Checkout Session IDs whose stock decrements have already been applied,
    making checkout.session.completed webhook handling idempotent across retries.
    """

    session_id = models.CharField(max_length=255, unique=True)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-processed_at"]

    def __str__(self) -> str:
        return self.session_id
