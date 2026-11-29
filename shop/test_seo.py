from django.test import TestCase
from django.urls import reverse


class SEOTests(TestCase):
    def test_robots_txt(self):
        url = reverse("robots_txt")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain")
        body = response.content.decode()
        self.assertIn("User-agent: *", body)
        self.assertIn("Disallow: /pos/", body)
        self.assertIn("Sitemap: http://testserver/sitemap.xml", body)

    def test_sitemap_xml(self):
        from django.utils import timezone

        from blog.models import BlogPost
        from .models import Brand, Product

        public_brand = Brand.objects.create(name="Public Brand", slug="public-brand")
        story_brand = Brand.objects.create(
            name="Story Brand", slug="story-brand", content_slug="deidei"
        )
        Brand.objects.create(name="Empty Brand", slug="empty-brand")

        Product.objects.create(
            stripe_product_id="prod_seo",
            stripe_price_id="price_seo",
            name="SEO Vase",
            slug="seo-vase",
            price=1000,
            stock_quantity=1,
            brand=public_brand,
            public=True,
        )
        BlogPost.objects.create(
            title="Published Ceramic Guide",
            slug="published-ceramic-guide",
            content="Guide content",
            date=timezone.now().date(),
            is_draft=False,
        )
        BlogPost.objects.create(
            title="Draft Ceramic Guide",
            slug="draft-ceramic-guide",
            content="Draft content",
            date=timezone.now().date(),
            is_draft=True,
        )

        url = reverse("django.contrib.sitemaps.views.sitemap")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml")
        content = response.content.decode()
        self.assertIn("/products/seo-vase/", content)
        self.assertIn("/fr/products/seo-vase/", content)
        self.assertIn("/de/products/seo-vase/", content)
        self.assertIn("/ja/products/seo-vase/", content)
        # Static pages included, cart excluded
        self.assertNotIn("/cart/</loc>", content)
        self.assertIn("/about-us/</loc>", content)
        self.assertIn("/contact/</loc>", content)
        self.assertIn("/care-instructions/</loc>", content)
        self.assertIn("/delivery-policy/</loc>", content)
        self.assertIn("/product-characteristics/</loc>", content)
        self.assertIn("/blog/</loc>", content)
        # Blog posts: published included, draft excluded
        self.assertIn("/blog/published-ceramic-guide/", content)
        self.assertIn("/de/blog/published-ceramic-guide/", content)
        self.assertNotIn("draft-ceramic-guide", content)
        # Brands: active/story included, empty excluded
        self.assertIn(f"/brands/{public_brand.slug}/", content)
        self.assertIn(f"/brands/{story_brand.slug}/", content)
        self.assertNotIn("/brands/empty-brand/", content)
