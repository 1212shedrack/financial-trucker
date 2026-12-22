"""Diagnose upload (media) storage configuration.

Usage:
    python manage.py check_storage              # configuration report only
    python manage.py check_storage --write-test # also write + delete a tiny test file

The report prints environment variable *names* and package availability only.
It never prints credential values.
"""
import importlib.util
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

from core.storage import missing_storage_settings


class Command(BaseCommand):
    help = 'Report whether profile photo / receipt upload storage is usable.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--write-test',
            action='store_true',
            help='Write and then delete a small test file in the configured storage.',
        )

    def handle(self, *args, **options):
        backend = settings.STORAGES['default']['BACKEND']
        self.stdout.write(f'Default storage backend : {backend}')
        self.stdout.write(f'Running on Vercel       : {getattr(settings, "IS_VERCEL", False)}')
        self.stdout.write(f'USE_SUPABASE_STORAGE    : {getattr(settings, "USE_SUPABASE_STORAGE", False)}')

        problems = []
        for package in ('storages', 'boto3'):
            available = importlib.util.find_spec(package) is not None
            self.stdout.write(f'Package {package:<16}: {"installed" if available else "MISSING"}')
            if not available and backend.startswith('storages.'):
                problems.append(f'Python package "{package}" is not installed.')

        if backend == 'core.storage.UnconfiguredStorage':
            missing = missing_storage_settings()
            problems.append(
                'Uploads are disabled. Set these environment variables: '
                + (', '.join(missing) or 'unknown')
            )

        if options['write_test'] and not problems:
            name = f'healthchecks/{uuid.uuid4().hex}.txt'
            try:
                saved = default_storage.save(name, ContentFile(b'pfams storage check'))
                default_storage.delete(saved)
                self.stdout.write(self.style.SUCCESS('Write test             : OK (file written and deleted)'))
            except Exception as error:  # report, don't crash
                problems.append(f'Write test failed: {error.__class__.__name__}: {error}')

        if problems:
            for problem in problems:
                self.stdout.write(self.style.ERROR(f'PROBLEM: {problem}'))
            self.stdout.write('See docs/api_requirements.md for configuration steps.')
        else:
            self.stdout.write(self.style.SUCCESS('Storage configuration looks complete.'))
