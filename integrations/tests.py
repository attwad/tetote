from io import StringIO
from unittest.mock import MagicMock, patch

import requests
import stripe
from django.core.management import call_command
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from integrations.models import ProcessedCheckoutSession
from integrations.views import (
    get_attr_or_key,
    handle_checkout_completed,
    sync_price,
    sync_product,
)
from shop.models import Product, ProductImage


class MockObject(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

    def to_dict(self):
        return self


@override_settings(STRIPE_WEBHOOK_SECRET="whsec_test_dummy")
@patch("integrations.views.requests.get")
class StripeIntegrationTest(TestCase):
    @patch("stripe.Price.list")
    @patch("stripe.Product.list")
    def test_sync_stripe_command(
        self, mock_product_list, mock_price_list, mock_requests_get
    ):
        # Mock product list
        mock_p1 = MockObject(
            {
                "id": "prod_1",
                "name": "Stripe Product 1",
                "images": ["http://test.com/img1.jpg"],
                "metadata": {},
                "created": 1700000000,
            }
        )

        mock_product_list.return_value.auto_paging_iter.return_value = [mock_p1]

        # Mock requests.get response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"fake image content"
        mock_requests_get.return_value = mock_response

        # Mock price list
        mock_price1 = MockObject(
            {
                "id": "price_1",
                "product": "prod_1",
                "unit_amount": 1500,
            }
        )

        mock_price_list.return_value.auto_paging_iter.return_value = [mock_price1]

        out = StringIO()
        call_command("sync_stripe", stdout=out)

        self.assertIn("Stripe sync completed!", out.getvalue())

        product = Product.objects.get(stripe_product_id="prod_1")
        self.assertEqual(product.stripe_name, "Stripe Product 1")
        self.assertEqual(product.price, 1500)
        self.assertEqual(product.stripe_price_id, "price_1")

        # Verify images were downloaded
        self.assertEqual(product.images.count(), 1)
        self.assertTrue(product.images.first().image_file)
        self.assertIn("img1", product.images.first().image_file.name)
        self.assertTrue(product.images.first().image_file.name.endswith(".jpg"))

    def test_sync_product_does_not_overwrite_price(self, mock_requests_get):
        # Create product with existing price
        Product.objects.create(
            stripe_product_id="prod_overwrite_test",
            stripe_price_id="price_fixed",
            name="Original",
            name_ja="Local Japanese name",
            description="Local description",
            description_ja="Local Japanese description",
            stripe_name="Original",
            slug="original",
            price=9900,
            stock_quantity=5,
            public=True,
        )

        # Update product (no price info in payload)
        product_data = {
            "id": "prod_overwrite_test",
            "name": "Updated Name",
            "description": "Provider description",
            "stock_quantity": 99,
            "images": ["http://test.com/new.jpg"],
            "created": 1700000000,
        }

        sync_product(product_data)

        product = Product.objects.get(stripe_product_id="prod_overwrite_test")
        self.assertEqual(product.stripe_name, "Updated Name")
        # Price must remain unchanged
        self.assertEqual(product.price, 9900)
        self.assertEqual(product.stripe_price_id, "price_fixed")
        self.assertEqual(product.stock_quantity, 5)
        self.assertEqual(product.name, "Original")
        self.assertEqual(product.name_ja, "Local Japanese name")
        self.assertEqual(product.description, "Local description")
        self.assertEqual(product.description_ja, "Local Japanese description")

    def test_sync_product_does_not_overwrite_manual_date(self, mock_requests_get):
        import datetime
        from django.utils import timezone

        # Create product with a specific manually set date
        manual_date = timezone.now() - datetime.timedelta(days=10)
        Product.objects.create(
            stripe_product_id="prod_date_test",
            name="Original",
            stripe_name="Original",
            slug="original",
            price=1000,
            date_added=manual_date,
            public=True,
        )

        # Update product via Stripe (simulated webhook/sync) with a different creation date
        stripe_created_date = 1700000000  # A different timestamp
        product_data = {
            "id": "prod_date_test",
            "name": "Updated Name",
            "images": [],
            "created": stripe_created_date,
        }

        sync_product(product_data)

        product = Product.objects.get(stripe_product_id="prod_date_test")
        self.assertEqual(product.stripe_name, "Updated Name")
        # date_added must remain the manual_date
        self.assertAlmostEqual(
            product.date_added.timestamp(), manual_date.timestamp(), places=0
        )

    def test_sync_product_does_not_overwrite_images(self, mock_requests_get):
        # Create product with existing images (with files)
        product = Product.objects.create(
            stripe_product_id="prod_img_test",
            name="Original",
            stripe_name="Original",
            slug="original",
            price=1000,
            public=True,
        )
        ProductImage.objects.create(
            product=product,
            url="http://test.com/original_main.jpg",
            image_file="product_images/original_main.jpg",
            order=0,
        )
        ProductImage.objects.create(
            product=product,
            url="http://test.com/original_gallery.jpg",
            image_file="product_images/original_gallery.jpg",
            order=1,
        )

        # Update product via Stripe (simulated webhook/sync)
        # Now it SHOULD NOT overwrite images if they already exist in Django
        product_data = {
            "id": "prod_img_test",
            "name": "Updated Name",
            "images": ["http://test.com/stripe_new.jpg"],
            "created": 1700000000,
        }

        sync_product(product_data)

        product.refresh_from_db()
        self.assertEqual(product.stripe_name, "Updated Name")
        # Images SHOULD NOT be updated, keeping Django's local truth
        self.assertEqual(product.images.count(), 2)
        self.assertIn("original_main.jpg", product.main_photo)

    def test_sync_price(self, mock_requests_get):
        Product.objects.create(
            stripe_product_id="prod_test",
            name="Test",
            slug="test",
            price=0,
            stock_quantity=0,
            public=True,
        )

        price_data = {"id": "price_test", "product": "prod_test", "unit_amount": 5000}

        sync_price(price_data)

        product = Product.objects.get(stripe_product_id="prod_test")
        self.assertEqual(product.stripe_price_id, "price_test")
        self.assertEqual(product.price, 5000)

    def test_sync_price_ignores_inactive(self, mock_requests_get):
        product = Product.objects.create(
            stripe_product_id="prod_test",
            name="Test",
            slug="test",
            price=1000,
            stripe_price_id="price_active",
            stock_quantity=0,
            public=True,
        )

        # Inactive price data
        price_data = {
            "id": "price_inactive",
            "product": "prod_test",
            "unit_amount": 5000,
            "active": False,
        }

        sync_price(price_data)

        product.refresh_from_db()
        self.assertEqual(product.stripe_price_id, "price_active")
        self.assertEqual(product.price, 1000)

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_product_updated(self, mock_construct, mock_requests_get):
        mock_construct.return_value = {
            "type": "product.updated",
            "data": {
                "object": {
                    "id": "prod_test",
                    "name": "Updated Name",
                    "images": [],
                    "metadata": {},
                    "created": 1700000000,
                }
            },
        }
        url = reverse("stripe_webhook")
        response = self.client.post(
            url,
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response.status_code, 200)
        product = Product.objects.get(stripe_product_id="prod_test")
        self.assertEqual(product.stripe_name, "Updated Name")

    @patch("stripe.checkout.Session.list_line_items")
    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_checkout_completed(
        self, mock_construct, mock_list_items, mock_requests_get
    ):
        product = Product.objects.create(
            stripe_product_id="prod_test",
            stripe_price_id="price_test",
            name="Test",
            slug="test",
            price=1000,
            stock_quantity=10,
            public=True,
        )

        mock_construct.return_value = {
            "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_test"}},
        }

        mock_item = MagicMock()
        mock_item.price.id = "price_test"
        mock_item.quantity = 2
        mock_list_items.return_value.auto_paging_iter.return_value = [mock_item]

        url = reverse("stripe_webhook")
        response = self.client.post(
            url,
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )

        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 8)
        mock_list_items.assert_called_once_with("cs_test", limit=100)
        self.assertTrue(
            ProcessedCheckoutSession.objects.filter(session_id="cs_test").exists()
        )
        self.assertEqual(
            str(ProcessedCheckoutSession.objects.get(session_id="cs_test")), "cs_test"
        )

        # Duplicate webhook delivery must be idempotent (no second stock decrement)
        response_dup = self.client.post(
            url,
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response_dup.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 8)
        # Fast-path prevented even re-fetching line items from Stripe
        self.assertEqual(mock_list_items.call_count, 1)

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_invalid_payload(self, mock_construct, mock_requests_get):
        mock_construct.side_effect = ValueError()
        url = reverse("stripe_webhook")
        response = self.client.post(
            url, data=b"invalid", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_invalid_signature(self, mock_construct, mock_requests_get):
        mock_construct.side_effect = stripe.error.SignatureVerificationError(
            "msg", "sig"
        )
        url = reverse("stripe_webhook")
        response = self.client.post(
            url, data=b"payload", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    @patch("integrations.views.sync_product")
    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_server_error(
        self, mock_construct, mock_sync_product, mock_requests_get
    ):
        mock_construct.return_value = {
            "type": "product.created",
            "data": {"object": {"id": "prod_err"}},
        }
        mock_sync_product.side_effect = RuntimeError("Database connection failed")
        url = reverse("stripe_webhook")
        response = self.client.post(
            url,
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response.status_code, 500)

    def test_get_attr_or_key(self, mock_requests_get):
        self.assertEqual(get_attr_or_key(None, "foo", default="default"), "default")
        self.assertEqual(get_attr_or_key({"foo": "bar"}, "foo"), "bar")
        self.assertEqual(get_attr_or_key({"other": "bar"}, "foo", default="def"), "def")
        self.assertEqual(get_attr_or_key(MockObject({"foo": "bar"}), "foo"), "bar")

        class SimpleObj:
            foo = "attr_val"

        self.assertEqual(get_attr_or_key(SimpleObj(), "foo"), "attr_val")
        self.assertEqual(
            get_attr_or_key(SimpleObj(), "missing", default="none"), "none"
        )

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_unconfigured_secret(
        self, mock_construct, mock_requests_get
    ):
        with self.settings(STRIPE_WEBHOOK_SECRET=""):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"payload",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="sig",
            )
            self.assertEqual(response.status_code, 500)
            mock_construct.assert_not_called()

    def test_stripe_webhook_rejects_get(self, mock_requests_get):
        response = self.client.get(reverse("stripe_webhook"))
        self.assertEqual(response.status_code, 405)

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_unexpected_construction_error(
        self, mock_construct, mock_requests_get
    ):
        mock_construct.side_effect = RuntimeError("Crypto failed")
        response = self.client.post(
            reverse("stripe_webhook"),
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response.status_code, 500)

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_price_events(self, mock_construct, mock_requests_get):
        product = Product.objects.create(
            stripe_product_id="prod_webhook_price",
            stripe_price_id="price_old",
            name="Prod Price",
            name_ja="Local Japanese name",
            description="Local description",
            description_ja="Local Japanese description",
            slug="prod-price",
            price=1000,
            stock_quantity=9,
            public=True,
        )
        mock_construct.return_value = {
            "type": "price.created",
            "data": {
                "object": {
                    "id": "price_new",
                    "product": "prod_webhook_price",
                    "unit_amount": 4500,
                    "active": True,
                }
            },
        }
        response = self.client.post(
            reverse("stripe_webhook"),
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.price, 4500)
        self.assertEqual(product.stripe_price_id, "price_new")
        self.assertEqual(product.stock_quantity, 9)
        self.assertEqual(product.name, "Prod Price")
        self.assertEqual(product.name_ja, "Local Japanese name")
        self.assertEqual(product.description, "Local description")
        self.assertEqual(product.description_ja, "Local Japanese description")

    @patch("stripe.Webhook.construct_event")
    def test_stripe_webhook_unhandled_event(self, mock_construct, mock_requests_get):
        mock_construct.return_value = {
            "type": "customer.created",
            "data": {"object": {}},
        }
        response = self.client.post(
            reverse("stripe_webhook"),
            data=b"payload",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig",
        )
        self.assertEqual(response.status_code, 200)

    def test_sync_product_missing_id(self, mock_requests_get):
        self.assertIsNone(sync_product({}))
        self.assertIsNone(sync_product({"name": "No ID"}))

    def test_sync_product_missing_created_fallback_to_now(self, mock_requests_get):
        product_data = {
            "id": "prod_no_created",
            "name": "No Created",
        }
        sync_product(product_data)
        prod = Product.objects.get(stripe_product_id="prod_no_created")
        self.assertIsNotNone(prod.date_added)

    def test_sync_product_image_name_fallback_without_extension(
        self, mock_requests_get
    ):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"image bytes"
        mock_requests_get.return_value = mock_response

        product_data = {
            "id": "prod_no_ext",
            "name": "No Ext",
            "images": ["http://test.com/no-extension-url"],
        }
        sync_product(product_data)
        prod = Product.objects.get(stripe_product_id="prod_no_ext")
        img = prod.images.first()
        self.assertIsNotNone(img)
        self.assertTrue(img.image_file.name.endswith(".jpg"))

    def test_sync_product_image_download_exception_handled(self, mock_requests_get):
        mock_requests_get.side_effect = requests.RequestException("Network timeout")

        product_data = {
            "id": "prod_img_exc",
            "name": "Img Exc",
            "images": ["http://test.com/fail.jpg"],
        }
        # Should not raise exception
        sync_product(product_data)
        prod = Product.objects.get(stripe_product_id="prod_img_exc")
        self.assertEqual(prod.images.count(), 1)
        self.assertFalse(prod.images.first().image_file)

    def test_sync_price_missing_product_or_price_id(self, mock_requests_get):
        self.assertIsNone(sync_price({}))
        self.assertIsNone(sync_price({"id": "pr_1"}))
        self.assertIsNone(sync_price({"product": "prod_1"}))

    def test_sync_price_unit_amount_is_none(self, mock_requests_get):
        product = Product.objects.create(
            stripe_product_id="prod_none_amt",
            stripe_price_id="pr_old",
            name="None Amt",
            slug="none-amt",
            price=2500,
            public=True,
        )
        sync_price(
            {
                "id": "pr_new_free",
                "product": "prod_none_amt",
                "unit_amount": None,
                "active": True,
            }
        )
        product.refresh_from_db()
        self.assertEqual(product.stripe_price_id, "pr_new_free")
        self.assertEqual(product.price, 2500)

    def test_sync_price_product_does_not_exist(self, mock_requests_get):
        sync_price(
            {
                "id": "pr_orphan",
                "product": "prod_nonexistent",
                "unit_amount": 5000,
                "active": True,
            }
        )
        self.assertFalse(
            Product.objects.filter(stripe_product_id="prod_nonexistent").exists()
        )

    def test_sync_price_unexpected_exception(self, mock_requests_get):
        with patch("shop.models.Product.objects.get") as mock_get:
            mock_get.side_effect = RuntimeError("DB error")
            with self.assertRaises(RuntimeError):
                sync_price(
                    {
                        "id": "pr_err",
                        "product": "prod_err",
                        "unit_amount": 1000,
                        "active": True,
                    }
                )

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_list_items_exception(
        self, mock_list_items, mock_requests_get
    ):
        mock_list_items.side_effect = stripe.error.APIError("Stripe unavailable")
        with self.assertRaises(stripe.error.APIError):
            handle_checkout_completed({"id": "cs_err"})

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_missing_session_id(
        self, mock_list_items, mock_requests_get
    ):
        handle_checkout_completed({})
        mock_list_items.assert_not_called()

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_missing_price_id(
        self, mock_list_items, mock_requests_get
    ):
        mock_item = MagicMock()
        mock_item.price = None
        mock_item.quantity = 1
        mock_list_items.return_value.auto_paging_iter.return_value = [mock_item]

        handle_checkout_completed({"id": "cs_no_price"})

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_product_not_found(
        self, mock_list_items, mock_requests_get
    ):
        mock_item = MagicMock()
        mock_item.price.id = "price_unmatched"
        mock_item.quantity = 2
        mock_list_items.return_value.auto_paging_iter.return_value = [mock_item]

        handle_checkout_completed({"id": "cs_unmatched"})

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_update_exception_rolls_back_idempotency(
        self, mock_list_items, mock_requests_get
    ):
        mock_item = MagicMock()
        mock_item.price.id = "price_err"
        mock_item.quantity = 1
        mock_list_items.return_value.auto_paging_iter.return_value = [mock_item]

        with patch("shop.models.Product.objects.filter") as mock_filter:
            mock_filter.side_effect = RuntimeError("Update failure")
            with self.assertRaises(RuntimeError):
                handle_checkout_completed({"id": "cs_fail"})

        # Transaction rolled back so a Stripe retry can still process cs_fail
        self.assertFalse(
            ProcessedCheckoutSession.objects.filter(session_id="cs_fail").exists()
        )

    @patch("stripe.checkout.Session.list_line_items")
    def test_handle_checkout_completed_race_condition_get_or_create(
        self, mock_list_items, mock_requests_get
    ):
        product = Product.objects.create(
            stripe_product_id="prod_race",
            stripe_price_id="price_race",
            name="Race Product",
            slug="race-product",
            price=1000,
            stock_quantity=5,
            public=True,
        )
        mock_item = MagicMock()
        mock_item.price.id = "price_race"
        mock_item.quantity = 1
        mock_list_items.return_value.auto_paging_iter.return_value = [mock_item]

        # Simulate concurrent worker inserting ProcessedCheckoutSession between
        # the fast-path check and the atomic get_or_create
        with patch.object(
            ProcessedCheckoutSession.objects,
            "get_or_create",
            return_value=(ProcessedCheckoutSession(session_id="cs_race"), False),
        ):
            handle_checkout_completed({"id": "cs_race"})

        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 5)

    def test_sync_product_unique_slug_and_non_ascii_fallback(self, mock_requests_get):
        sync_product({"id": "prod_dup_1", "name": "Matcha Bowl", "images": []})
        sync_product({"id": "prod_dup_2", "name": "Matcha Bowl", "images": []})
        sync_product({"id": "prod_jp_1", "name": "陶器", "images": []})

        p1 = Product.objects.get(stripe_product_id="prod_dup_1")
        p2 = Product.objects.get(stripe_product_id="prod_dup_2")
        p_jp = Product.objects.get(stripe_product_id="prod_jp_1")
        self.assertEqual(p1.slug, "matcha-bowl")
        self.assertEqual(p2.slug, "matcha-bowl-2")
        self.assertEqual(p_jp.slug, "prod_jp_1")

    @patch("stripe.Price.retrieve")
    @patch("stripe.Price.list")
    @patch("stripe.Product.list")
    def test_sync_stripe_prefers_default_price_and_newest_fallback(
        self,
        mock_product_list,
        mock_price_list,
        mock_price_retrieve,
        mock_requests_get,
    ):
        # Product 1: expanded active default_price -> should NOT call Price.list
        mock_p1 = MockObject(
            {
                "id": "prod_def_exp",
                "name": "Default Expanded",
                "images": [],
                "metadata": {},
                "default_price": MockObject(
                    {
                        "id": "price_def_exp",
                        "product": "prod_def_exp",
                        "unit_amount": 3200,
                        "active": True,
                    }
                ),
            }
        )
        # Product 2: string default_price ID -> should retrieve it directly
        mock_p2 = MockObject(
            {
                "id": "prod_def_str",
                "name": "Default String",
                "images": [],
                "metadata": {},
                "default_price": "price_def_str",
            }
        )
        mock_price_retrieve.return_value = MockObject(
            {
                "id": "price_def_str",
                "product": "prod_def_str",
                "unit_amount": 4100,
                "active": True,
            }
        )
        # Product 3: no default_price -> should pick FIRST (newest) active price from Price.list
        mock_p3 = MockObject(
            {
                "id": "prod_multi_price",
                "name": "Multi Price",
                "images": [],
                "metadata": {},
            }
        )
        mock_price_list.return_value.auto_paging_iter.return_value = [
            MockObject(
                {
                    "id": "price_newest",
                    "product": "prod_multi_price",
                    "unit_amount": 5500,
                    "active": True,
                }
            ),
            MockObject(
                {
                    "id": "price_older",
                    "product": "prod_multi_price",
                    "unit_amount": 2000,
                    "active": True,
                }
            ),
        ]

        mock_product_list.return_value.auto_paging_iter.return_value = [
            mock_p1,
            mock_p2,
            mock_p3,
        ]

        call_command("sync_stripe", stdout=StringIO())

        self.assertEqual(
            Product.objects.get(stripe_product_id="prod_def_exp").stripe_price_id,
            "price_def_exp",
        )
        self.assertEqual(
            Product.objects.get(stripe_product_id="prod_def_str").stripe_price_id,
            "price_def_str",
        )
        p3 = Product.objects.get(stripe_product_id="prod_multi_price")
        self.assertEqual(p3.stripe_price_id, "price_newest")
        self.assertEqual(p3.price, 5500)
        mock_price_list.assert_called_once_with(product="prod_multi_price", active=True)

    @patch("stripe.Price.list")
    @patch("stripe.Product.list")
    def test_sync_stripe_command_retry_and_failure(
        self, mock_product_list, mock_price_list, mock_requests_get
    ):
        mock_product_list.side_effect = stripe.error.APIConnectionError("Conn failed")
        out = StringIO()
        with patch("time.sleep"):
            with self.assertRaises(stripe.error.APIConnectionError):
                call_command("sync_stripe", stdout=out)
        self.assertIn("Stripe API error after 3 attempts", out.getvalue())


class CheckoutStockTest(TransactionTestCase):
    def setUp(self):
        self.list_line_items = self.enterContext(
            patch("stripe.checkout.Session.list_line_items")
        )

    def create_product(self, slug, stock, price_id="price_fixture"):
        return Product.objects.create(
            stripe_product_id=f"prod_{slug}",
            stripe_price_id=price_id,
            name=slug,
            slug=slug,
            price=1000,
            stock_quantity=stock,
        )

    def set_line_items(self, *lines):
        self.list_line_items.return_value.auto_paging_iter.return_value = [
            {"price": {"id": price_id}, "quantity": quantity}
            for price_id, quantity in lines
        ]

    def test_exact_fill_and_next_checkout_warns_only_after_commit(self):
        product = self.create_product("fixture", 4)
        self.set_line_items((product.stripe_price_id, 4))
        with self.assertNoLogs("integrations.views", level="WARNING"):
            handle_checkout_completed({"id": "cs_exact_fill"})
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 0)

        self.set_line_items((product.stripe_price_id, 2))
        with self.assertLogs("integrations.views", level="WARNING") as warnings:
            with transaction.atomic():
                handle_checkout_completed({"id": "cs_after_fill"})
                product.refresh_from_db()
                self.assertEqual(product.stock_quantity, 0)
                self.assertEqual(warnings.records, [])

        self.assertEqual(len(warnings.records), 1)
        self.assertEqual(
            warnings.records[0].getMessage(),
            f"Checkout oversell for product {product.pk}. Requested 2, available 0, shortage 2.",
        )
        self.assertEqual(ProcessedCheckoutSession.objects.count(), 2)

    def test_duplicate_price_rows_and_repeated_lines_use_current_stock(self):
        first = self.create_product("first", 4)
        second = self.create_product("second", 8)
        self.set_line_items((first.stripe_price_id, 6), (first.stripe_price_id, 4))

        with self.assertLogs("integrations.views", level="WARNING") as warnings:
            handle_checkout_completed({"id": "cs_repeated_price"})
            first.refresh_from_db()
            second.refresh_from_db()
            self.assertEqual((first.stock_quantity, second.stock_quantity), (0, 0))
        self.assertCountEqual(
            [record.getMessage() for record in warnings.records],
            [
                f"Checkout oversell for product {first.pk}. Requested 6, available 4, shortage 2.",
                f"Checkout oversell for product {first.pk}. Requested 4, available 0, shortage 4.",
                f"Checkout oversell for product {second.pk}. Requested 4, available 2, shortage 2.",
            ],
        )

        with self.assertNoLogs("integrations.views", level="WARNING"):
            handle_checkout_completed({"id": "cs_repeated_price"})
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.stock_quantity, second.stock_quantity), (0, 0))
        self.assertEqual(ProcessedCheckoutSession.objects.count(), 1)
        self.list_line_items.assert_called_once_with("cs_repeated_price", limit=100)

    def test_rolled_back_checkout_discards_warning_and_can_retry(self):
        product = self.create_product("rollback", 4)
        self.set_line_items((product.stripe_price_id, 6))

        with self.assertNoLogs("integrations.views", level="WARNING"):
            with self.assertRaisesMessage(RuntimeError, "Abort checkout"):
                with transaction.atomic():
                    handle_checkout_completed({"id": "cs_rollback"})
                    self.assertTrue(
                        ProcessedCheckoutSession.objects.filter(
                            session_id="cs_rollback"
                        ).exists()
                    )
                    raise RuntimeError("Abort checkout")

        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 4)
        self.assertFalse(ProcessedCheckoutSession.objects.exists())

        with self.assertLogs("integrations.views", level="WARNING") as warnings:
            handle_checkout_completed({"id": "cs_rollback"})
        self.assertEqual(len(warnings.records), 1)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 0)
        self.assertTrue(ProcessedCheckoutSession.objects.exists())
        self.assertEqual(self.list_line_items.call_count, 2)


class StripeAtomicSeparationTest(TransactionTestCase):
    @patch("integrations.views.requests.get")
    def test_sync_product_downloads_images_outside_transaction(self, mock_requests_get):
        was_inside_atomic = None

        def fake_get(url, timeout=10):
            nonlocal was_inside_atomic
            was_inside_atomic = connection.in_atomic_block
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.content = b"fake image data"
            return mock_resp

        mock_requests_get.side_effect = fake_get

        product_data = {
            "id": "prod_atomic_test",
            "name": "Atomic Test Product",
            "images": ["http://test.com/atomic.jpg"],
            "created": 1700000000,
        }

        sync_product(product_data)

        self.assertEqual(mock_requests_get.call_count, 1)
        self.assertFalse(was_inside_atomic)
        product = Product.objects.get(stripe_product_id="prod_atomic_test")
        self.assertEqual(product.images.count(), 1)
        self.assertTrue(product.images.first().image_file)

    @patch("integrations.views.requests.get")
    def test_sync_product_db_error_does_not_download_images(self, mock_requests_get):
        with patch("shop.models.Product.objects.get_or_create") as mock_create:
            mock_create.side_effect = RuntimeError("DB connection error")
            product_data = {
                "id": "prod_db_err",
                "name": "DB Error Product",
                "images": ["http://test.com/fail.jpg"],
            }
            with self.assertRaises(RuntimeError):
                sync_product(product_data)

        mock_requests_get.assert_not_called()

    @patch("integrations.views.requests.get")
    def test_sync_product_multiple_images_outside_transaction(self, mock_requests_get):
        download_states = []

        def fake_get(url, timeout=10):
            download_states.append(connection.in_atomic_block)
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.content = b"fake image data"
            return mock_resp

        mock_requests_get.side_effect = fake_get

        product_data = {
            "id": "prod_multi_img",
            "name": "Multi Image Product",
            "images": [
                "http://test.com/img1.jpg",
                "http://test.com/img2.jpg",
            ],
            "created": 1700000000,
        }

        sync_product(product_data)

        self.assertEqual(len(download_states), 2)
        self.assertTrue(all(state is False for state in download_states))
        product = Product.objects.get(stripe_product_id="prod_multi_img")
        self.assertEqual(product.images.count(), 2)
