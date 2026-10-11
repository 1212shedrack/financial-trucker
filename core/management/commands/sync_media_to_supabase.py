import os
from pathlib import Path
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Uploads existing local media files to the configured Supabase storage bucket'

    def handle(self, *args, **options):
        media_root = Path(settings.MEDIA_ROOT)
        if not media_root.exists():
            self.stdout.write(self.style.WARNING(f"Media root does not exist: {media_root}"))
            return

        self.stdout.write(self.style.NOTICE(f"Scanning media files in: {media_root}"))
        self.stdout.write(self.style.NOTICE(f"Storage backend: {default_storage.__class__.__name__}"))

        uploaded_count = 0
        skipped_count = 0
        error_count = 0

        for root, dirs, files in os.walk(media_root):
            for file_name in files:
                full_path = Path(root) / file_name
                rel_path = str(full_path.relative_to(media_root)).replace('\\', '/')

                try:
                    if default_storage.exists(rel_path):
                        self.stdout.write(f"  [SKIPPED] Already in bucket: {rel_path}")
                        skipped_count += 1
                        continue

                    self.stdout.write(f"  [UPLOADING] {rel_path} ...", ending="")
                    with open(full_path, 'rb') as f:
                        default_storage.save(rel_path, f)
                    self.stdout.write(self.style.SUCCESS(" OK"))
                    uploaded_count += 1
                except Exception as exc:
                    self.stdout.write(self.style.ERROR(f" FAILED: {exc}"))
                    error_count += 1

        self.stdout.write("\n" + "=" * 50)
        self.stdout.write(self.style.SUCCESS(f"Migration completed!"))
        self.stdout.write(f"Uploaded: {uploaded_count}")
        self.stdout.write(f"Skipped : {skipped_count}")
        self.stdout.write(f"Errors  : {error_count}")
        self.stdout.write("=" * 50)
