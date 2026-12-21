from django.utils.deconstruct import deconstructible

from config.storage_backends import (
    PrivateDocumentStorage as SupabasePrivateDocumentStorage,
)


@deconstructible
class PrivateDocumentStorage(SupabasePrivateDocumentStorage):
    """
    Keep the historical import path for existing migrations,
    while using the Supabase private bucket backend.
    """
    pass
