import stripe
import time
from django.conf import settings
from django.core.management.base import BaseCommand
from integrations.views import get_attr_or_key, sync_price, sync_product


class Command(BaseCommand):
    help = "Surgically sync products and prices from Stripe"

    def _sync_product_price(self, product_obj) -> None:
        default_price = get_attr_or_key(product_obj, "default_price")

        if default_price:
            if isinstance(default_price, str):
                price_obj = stripe.Price.retrieve(default_price)
                price_dict = (
                    price_obj.to_dict() if hasattr(price_obj, "to_dict") else price_obj
                )
            else:
                price_dict = (
                    default_price.to_dict()
                    if hasattr(default_price, "to_dict")
                    else default_price
                )

            if get_attr_or_key(price_dict, "active", True):
                sync_price(price_dict)
                return

        # Fall back to the newest active price (Stripe returns prices newest-first)
        prices = stripe.Price.list(
            product=product_obj.id, active=True
        ).auto_paging_iter()
        for price in prices:
            price_dict = price.to_dict() if hasattr(price, "to_dict") else price
            if get_attr_or_key(price_dict, "active", True):
                sync_price(price_dict)
                return

    def handle(self, *args, **options):
        stripe.api_key = settings.STRIPE_SECRET_KEY

        max_retries = 3
        retry_delay = 5  # seconds

        for attempt in range(max_retries):
            try:
                self.stdout.write("Fetching products from Stripe...")
                # Expand default_price to avoid extra API calls and prefer Stripe's canonical price
                products = stripe.Product.list(
                    active=True, expand=["data.default_price"]
                ).auto_paging_iter()

                count = 0
                for p in products:
                    self.stdout.write(f"Syncing product: {p.name} ({p.id})")
                    sync_product(p.to_dict())
                    count += 1
                    self._sync_product_price(p)

                self.stdout.write(
                    self.style.SUCCESS(
                        f"Stripe sync completed! {count} products processed."
                    )
                )
                return  # Success
            except (stripe.error.APIError, stripe.error.APIConnectionError) as e:
                if attempt < max_retries - 1:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Stripe API error: {e}. Retrying in {retry_delay}s... (Attempt {attempt + 1}/{max_retries})"
                        )
                    )
                    time.sleep(retry_delay)
                    retry_delay *= 2  # Exponential backoff
                else:
                    self.stdout.write(
                        self.style.ERROR(
                            f"Stripe API error after {max_retries} attempts: {e}"
                        )
                    )
                    raise e
