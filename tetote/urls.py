from typing import List

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.sitemaps import Sitemap
from django.contrib.sitemaps.views import sitemap
from django.http import HttpRequest, HttpResponse
from django.urls import include, path, reverse
from blog.sitemaps import BlogSitemap
from integrations.views import stripe_webhook
from markdownx.views import ImageUploadView, MarkdownifyView

from shop.sitemaps import BrandSitemap, ProductSitemap


class StaticViewSitemap(Sitemap):
    i18n = True
    priority = 0.5
    changefreq = "monthly"

    def items(self) -> List[str]:
        return [
            "shop:home",
            "shop:product_list",
            "shop:about_us",
            "shop:contact",
            "shop:care_instructions",
            "shop:product_characteristics",
            "shop:delivery_policy",
            "shop:privacy_policy",
            "shop:return_policy",
            "shop:terms",
            "blog:index",
        ]

    def location(self, item: str) -> str:
        return reverse(item)


sitemaps = {
    "static": StaticViewSitemap,
    "products": ProductSitemap,
    "brands": BrandSitemap,
    "blog": BlogSitemap,
}


def robots_txt(request: HttpRequest) -> HttpResponse:
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /pos/",
        f"Sitemap: {request.build_absolute_uri('/sitemap.xml')}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


urlpatterns = [
    # Exempt from i18n_patterns (like webhooks)
    path("stripe/webhook/", stripe_webhook, name="stripe_webhook"),
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    path("robots.txt", robots_txt, name="robots_txt"),
    path(
        "markdownx/upload/",
        staff_member_required(ImageUploadView.as_view()),
        name="markdownx_upload",
    ),
    path(
        "markdownx/markdownify/",
        staff_member_required(MarkdownifyView.as_view()),
        name="markdownx_markdownify",
    ),
]

urlpatterns += i18n_patterns(
    path("i18n/", include("django.conf.urls.i18n")),
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("shop.urls")),
    path("blog/", include("blog.urls")),
    prefix_default_language=False,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
