import datetime

from django.contrib.sitemaps import Sitemap
from django.db.models import QuerySet

from .models import BlogPost


class BlogSitemap(Sitemap):
    i18n = True
    changefreq = "weekly"
    priority = 0.6

    def items(self) -> QuerySet[BlogPost]:
        return BlogPost.objects.filter(is_draft=False)

    def lastmod(self, obj: BlogPost) -> datetime.datetime:
        return obj.updated_at
