from django.core.management.base import BaseCommand
from django.db.models import Q

from shop.models import ProductImage


class Command(BaseCommand):
    help = "Generate resized WebP thumbnails for existing ProductImage records"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Regenerate thumbnails even if thumbnail_file already exists",
        )

    def handle(self, *args, **options):
        force = options["force"]
        queryset = ProductImage.objects.exclude(
            Q(image_file="") | Q(image_file__isnull=True)
        )
        if not force:
            queryset = queryset.filter(
                Q(thumbnail_file="") | Q(thumbnail_file__isnull=True)
            )

        generated = 0
        skipped = 0
        for img in queryset.iterator():
            if img.generate_thumbnail():
                generated += 1
            else:
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(f"Thumbnails generated: {generated}, skipped: {skipped}")
        )
