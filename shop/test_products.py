from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from shop.models import Brand, Glaze, Product, ProductType


class ProductModelTest(TestCase):
    def setUp(self):
        self.brand = Brand.objects.create(name="Bizen", slug="bizen")
        self.glaze = Glaze.objects.create(name="Glaze 1", slug="g1")
        self.type = ProductType.objects.create(name="Type 1", slug="t1")
        self.product = Product.objects.create(
            stripe_product_id="prod_123",
            stripe_price_id="price_123",
            name="Vase",
            slug="vase",
            price=10000,
            stock_quantity=5,
            brand=self.brand,
            glaze=self.glaze,
            product_type=self.type,
            public=True,
        )

    def test_price_in_chf(self):
        self.assertEqual(self.product.price_in_chf, 100.0)

    def test_is_in_stock(self):
        self.assertTrue(self.product.is_in_stock)
        self.product.stock_quantity = 0
        self.product.save()
        self.assertFalse(self.product.is_in_stock)

    def test_public_field_defaults_to_static_false(self):
        public_field = Product._meta.get_field("public")
        self.assertIs(public_field.default, False)

    def test_product_image_generates_webp_thumbnail_and_command(self):
        from io import BytesIO, StringIO
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.management import call_command
        from django.test import override_settings
        from PIL import Image

        from shop.models import ProductImage

        # Empty gallery fallback
        self.assertEqual(self.product.main_thumbnail, "")

        # Create a 1200x900 PNG in memory
        buf = BytesIO()
        Image.new("RGB", (1200, 900), color=(74, 93, 78)).save(buf, format="PNG")
        png_bytes = buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                img = ProductImage.objects.create(
                    product=self.product,
                    image_file=SimpleUploadedFile(
                        "pottery.png", png_bytes, content_type="image/png"
                    ),
                    order=0,
                )
                self.assertTrue(bool(img.thumbnail_file))
                self.assertTrue(img.thumbnail_file.name.endswith(".webp"))
                self.assertEqual(img.thumbnail_url, img.thumbnail_file.url)
                self.assertEqual(self.product.main_thumbnail, img.thumbnail_file.url)

                with Image.open(img.thumbnail_file.path) as thumb:
                    self.assertLessEqual(thumb.width, 640)
                    self.assertLessEqual(thumb.height, 640)
                    self.assertEqual(thumb.format, "WEBP")

                # Missing image_file returns False safely
                empty_img = ProductImage.objects.create(product=self.product, order=1)
                self.assertFalse(empty_img.generate_thumbnail())
                self.assertEqual(empty_img.thumbnail_url, "")

                # Test generate_thumbnails command (including --force and skipped broken file)
                broken_img = ProductImage.objects.create(
                    product=self.product,
                    image_file="product_images/nonexistent.jpg",
                    order=2,
                )
                self.assertEqual(broken_img.thumbnail_url, broken_img.image_url)

                out = StringIO()
                call_command("generate_thumbnails", stdout=out)
                self.assertIn("Thumbnails generated: 0, skipped: 1", out.getvalue())

                out_force = StringIO()
                call_command("generate_thumbnails", "--force", stdout=out_force)
                self.assertIn(
                    "Thumbnails generated: 1, skipped: 1", out_force.getvalue()
                )


class SoonInStockTests(TestCase):
    def setUp(self):
        self.brand = Brand.objects.create(name="Test Brand", slug="test-brand")

        # Product 1: In Stock
        self.p_in_stock = Product.objects.create(
            stripe_product_id="prod_in",
            stripe_price_id="price_in",
            name="In Stock Product",
            slug="in-stock",
            price=1000,
            stock_quantity=5,
            brand=self.brand,
            public=True,
        )

        # Product 2: Out of Stock
        self.p_out_stock = Product.objects.create(
            stripe_product_id="prod_out",
            stripe_price_id="price_out",
            name="Out of Stock Product",
            slug="out-of-stock",
            price=1000,
            stock_quantity=0,
            brand=self.brand,
            public=True,
        )

        # Product 3: Soon in Stock
        self.p_soon = Product.objects.create(
            stripe_product_id="prod_soon",
            stripe_price_id="price_soon",
            name="Soon in Stock Product",
            slug="soon-in-stock",
            price=1000,
            stock_quantity=0,
            soon_in_stock=True,
            brand=self.brand,
            public=True,
        )

    def test_product_list_filter_soon(self):
        # Test the 'soon' filter
        response = self.client.get(reverse("shop:product_list") + "?stock=soon")
        self.assertEqual(len(response.context["products"]), 1)
        self.assertEqual(response.context["products"][0].id, self.p_soon.id)

    def test_product_list_display(self):
        response = self.client.get(reverse("shop:product_list"))
        content = response.content.decode()

        # Check for badges
        self.assertIn("Soon in stock", content)
        self.assertIn("Out of Stock", content)

        # Switch to Japanese
        with translation.override("ja"):
            response = self.client.get(reverse("shop:product_list"))
            content = response.content.decode()
            self.assertIn("入荷予定", content)

    def test_product_detail_display(self):
        # Detail view for Soon in Stock
        response = self.client.get(
            reverse("shop:product_detail", kwargs={"product_slug": self.p_soon.slug})
        )
        content = response.content.decode()
        self.assertIn("Soon in stock", content)
        self.assertNotIn("Out of Stock", content)

        # Switch to Japanese
        with translation.override("ja"):
            response = self.client.get(
                reverse(
                    "shop:product_detail", kwargs={"product_slug": self.p_soon.slug}
                )
            )
            content = response.content.decode()
            self.assertIn("入荷予定", content)
