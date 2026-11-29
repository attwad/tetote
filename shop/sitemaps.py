import datetime

from django.contrib.sitemaps import Sitemap
from django.db.models import Count, Q, QuerySet
from .models import Brand, Product


class ProductSitemap(Sitemap):
    i18n = True
    changefreq = "weekly"
    priority = 0.8

    def items(self) -> QuerySet[Product]:
        return Product.objects.filter(public=True, pos_only=False)

    def lastmod(self, obj: Product) -> datetime.datetime:
        return obj.date_added


class BrandSitemap(Sitemap):
    i18n = True
    changefreq = "monthly"
    priority = 0.5

    def items(self) -> QuerySet[Brand]:
        return (
            Brand.objects.annotate(
                public_product_count=Count(
                    "products",
                    filter=Q(products__public=True, products__pos_only=False),
                )
            )
            .filter(Q(public_product_count__gt=0) | ~Q(content_slug=""))
            .order_by("name")
        )
