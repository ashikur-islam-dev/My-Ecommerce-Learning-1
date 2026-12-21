import sys
import tempfile
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible
from storages.backends.s3 import S3Storage


def get_supabase_storage_options(bucket_setting):
    bucket_name = getattr(settings, bucket_setting, "")

    if not bucket_name:
        raise ImproperlyConfigured(
            f"{bucket_setting} is not configured."
        )

    required = {
        "SUPABASE_S3_ACCESS_KEY_ID": settings.SUPABASE_S3_ACCESS_KEY_ID,
        "SUPABASE_S3_SECRET_ACCESS_KEY": settings.SUPABASE_S3_SECRET_ACCESS_KEY,
        "SUPABASE_S3_ENDPOINT_URL": settings.SUPABASE_S3_ENDPOINT_URL,
        "SUPABASE_S3_REGION": settings.SUPABASE_S3_REGION,
    }

    missing = [key for key, value in required.items() if not value]

    if missing:
        raise ImproperlyConfigured(
            "Missing Supabase storage settings: "
            + ", ".join(missing)
        )

    return {
        "bucket_name": bucket_name,
        "access_key": settings.SUPABASE_S3_ACCESS_KEY_ID,
        "secret_key": settings.SUPABASE_S3_SECRET_ACCESS_KEY,
        "endpoint_url": settings.SUPABASE_S3_ENDPOINT_URL,
        "region_name": settings.SUPABASE_S3_REGION,
        "addressing_style": "path",
        "signature_version": "s3v4",
        "default_acl": None,
        "file_overwrite": False,
        "querystring_auth": False,
    }


class PublicMediaStorage(S3Storage):
    def __init__(self, **kwargs):
        options = get_supabase_storage_options(
            "SUPABASE_PUBLIC_BUCKET"
        )
        options["querystring_auth"] = False
        super().__init__(**(options | kwargs))

    def url(self, name, parameters=None, expire=None, http_method=None):
        base_url = settings.SUPABASE_URL.rstrip("/")
        bucket = quote(self.bucket_name, safe="")
        file_path = quote(name.lstrip("/"), safe="/")

        return (
            f"{base_url}/storage/v1/object/public/"
            f"{bucket}/{file_path}"
        )


_TEST_PRIVATE_DIR = (
    tempfile.TemporaryDirectory(prefix="rongora-private-test-")
    if "test" in sys.argv
    else None
)


@deconstructible
class PrivateDocumentStorage(Storage):
    def __init__(self):
        if getattr(settings, "TESTING", False) or _TEST_PRIVATE_DIR is not None:
            self._storage = FileSystemStorage(
                location=(
                    _TEST_PRIVATE_DIR.name
                    if _TEST_PRIVATE_DIR is not None
                    else tempfile.mkdtemp(prefix="rongora-private-test-")
                ),
                base_url=None,
                file_permissions_mode=0o600,
                directory_permissions_mode=0o700,
            )
        else:
            options = get_supabase_storage_options(
                "SUPABASE_PRIVATE_BUCKET"
            )
            options["querystring_auth"] = True
            self._storage = S3Storage(**options)

    # Explicit delegation is required because Storage already defines
    # these methods; __getattr__ cannot intercept inherited methods.
    def _open(self, name, mode="rb"):
        return self._storage.open(name, mode)

    def _save(self, name, content):
        return self._storage.save(name, content)

    def exists(self, name):
        return self._storage.exists(name)

    def delete(self, name):
        return self._storage.delete(name)

    def size(self, name):
        return self._storage.size(name)

    def listdir(self, path):
        return self._storage.listdir(path)

    def get_accessed_time(self, name):
        return self._storage.get_accessed_time(name)

    def get_created_time(self, name):
        return self._storage.get_created_time(name)

    def get_modified_time(self, name):
        return self._storage.get_modified_time(name)

    def get_valid_name(self, name):
        return self._storage.get_valid_name(name)

    def get_available_name(self, name, max_length=None):
        return self._storage.get_available_name(
            name, max_length=max_length
        )

    def __getattr__(self, name):
        return getattr(self._storage, name)

    def url(self, name):
        raise ValueError("Private documents do not have public URLs.")
