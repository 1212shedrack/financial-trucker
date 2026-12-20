import logging

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import Storage

logger = logging.getLogger('pfams')


def missing_storage_settings():
    """Names of required storage environment variables that are not set.

    Only variable *names* are returned, never values, so the result is safe
    to write to logs and management-command output.
    """
    if not getattr(settings, 'USE_SUPABASE_STORAGE', False):
        # Vercel forces remote storage even if USE_SUPABASE_STORAGE is unset.
        return ['USE_SUPABASE_STORAGE (set to True)'] + list(
            getattr(settings, 'SUPABASE_STORAGE_MISSING_SETTINGS', [])
        )
    return list(getattr(settings, 'SUPABASE_STORAGE_MISSING_SETTINGS', []))


def storage_not_configured_message():
    missing = missing_storage_settings()
    detail = ', '.join(missing) if missing else 'unknown setting'
    return (
        'Upload storage is not configured. Missing environment variable(s): '
        f'{detail}. See docs/api_requirements.md.'
    )


class UnconfiguredStorage(Storage):
    """Placeholder storage used on serverless hosts without object storage.

    Vercel's filesystem is read-only and ephemeral, so files can't be written
    to local disk there. Instead of failing in an obscure way, this backend
    raises ImproperlyConfigured with the names of the missing settings. Views
    catch that and show a friendly message.
    """

    def _raise(self):
        message = storage_not_configured_message()
        logger.error(message)
        raise ImproperlyConfigured(message)

    def _open(self, name, mode='rb'):
        self._raise()

    def _save(self, name, content):
        self._raise()

    def exists(self, name):
        return False

    def url(self, name):
        return ''

    def delete(self, name):
        return None
