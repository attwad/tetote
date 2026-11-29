import os
from django.test import TestCase
from django.urls import reverse
from django.conf import settings
from shop.models import Brand


class BrandDetailViewTest(TestCase):
    def setUp(self):
        self.brand = Brand.objects.create(
            name="Test Brand",
            slug="test-brand",
            content_slug="test-brand",
        )
        # Create a dummy markdown file for testing
        templates_dir = settings.TEMPLATES[0]["DIRS"][0]
        self.content_dir = os.path.join(
            templates_dir, "shop", "content", "brands", "test-brand"
        )
        os.makedirs(self.content_dir, exist_ok=True)
        self.en_file = os.path.join(self.content_dir, "en.md")
        with open(self.en_file, "w", encoding="utf-8") as f:
            f.write("# Test Brand Content\nThis is a test description.")

    def tearDown(self):
        # Clean up dummy markdown file
        if os.path.exists(self.en_file):
            os.remove(self.en_file)
        if os.path.exists(self.content_dir):
            os.removedirs(self.content_dir)

    def test_brand_detail_view_status_code(self):
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_brand_detail_view_template(self):
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        self.assertTemplateUsed(response, "shop/brand_detail.html")

    def test_brand_detail_view_context(self):
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        self.assertEqual(response.context["brand"], self.brand)

    def test_brand_detail_view_content(self):
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        self.assertContains(response, self.brand.name)
        self.assertContains(response, "Test Brand Content")
        self.assertContains(response, "This is a test description.")

    def test_brand_detail_view_404(self):
        url = reverse("shop:brand_detail", kwargs={"brand_slug": "non-existent"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_product_list_links_to_brand(self):
        """Test that the product list page contains a link to the brand story."""
        from .models import Product

        Product.objects.create(
            stripe_product_id="prod_link_test",
            stripe_price_id="price_link_test",
            name="Linked Product",
            slug="linked-product",
            price=1000,
            stock_quantity=5,
            brand=self.brand,
            public=True,
        )
        url = reverse("shop:product_list")
        response = self.client.get(url)
        brand_url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        self.assertContains(response, f'href="{brand_url}"')

    def test_product_detail_links_to_brand(self):
        """Test that the product detail page contains a link to the brand story."""
        from .models import Product

        product = Product.objects.create(
            stripe_product_id="prod_detail_link_test",
            stripe_price_id="price_detail_link_test",
            name="Detail Linked Product",
            slug="detail-linked-product",
            price=1000,
            stock_quantity=5,
            brand=self.brand,
            public=True,
        )
        url = reverse("shop:product_detail", kwargs={"product_slug": product.slug})
        response = self.client.get(url)
        brand_url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        self.assertContains(response, f'href="{brand_url}"')

    def test_brand_detail_view_collection_link(self):
        """Test that the 'View the Collection' button links to the filtered product list."""
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        filter_url = reverse("shop:product_list") + f"?brand={self.brand.slug}"
        self.assertContains(response, f'href="{filter_url}"')

    def test_brand_detail_hero_image_not_hardcoded_to_deidei(self):
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        # Non-deidei brand without hero_image must NOT render deidei.jpg
        url = reverse("shop:brand_detail", kwargs={"brand_slug": self.brand.slug})
        response = self.client.get(url)
        self.assertNotContains(response, "deidei.jpg")

        # Deidei brand without uploaded hero_image keeps fallback deidei.jpg
        deidei = Brand.objects.create(name="Deidei", slug="deidei")
        deidei_resp = self.client.get(
            reverse("shop:brand_detail", kwargs={"brand_slug": deidei.slug})
        )
        self.assertContains(deidei_resp, "deidei.jpg")

        # Brand with uploaded hero_image renders its own hero_image
        gif_bytes = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x01D\x00;"
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.brand.hero_image = SimpleUploadedFile(
                    "custom_hero.gif", gif_bytes, content_type="image/gif"
                )
                self.brand.save()
                hero_resp = self.client.get(url)
                self.assertContains(hero_resp, "custom_hero")
                self.assertNotContains(hero_resp, "deidei.jpg")
