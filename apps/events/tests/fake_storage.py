"""A fake of the few google.cloud.storage calls GcsInbox makes (app/sources/muse/inbox.py). One bucket, files in a dict."""


class Conflict(Exception):
    """What Cloud Storage raises when if_generation_match=0 and the file exists."""


class FakeStorage:
    def __init__(self, fail: bool = False, unreadable: set[str] | None = None):
        self.files: dict[str, str] = {}
        self.content_types: dict[str, str] = {}
        self.fail = fail                                  # every upload fails
        self.unreadable = unreadable or set()             # these file names fail to download
        self.bucket_name = None

    def bucket(self, name):
        self.bucket_name = name
        return self

    def blob(self, name):
        return FakeBlob(self, name)

    def list_blobs(self, prefix=""):
        return [FakeBlob(self, name) for name in self.files if name.startswith(prefix)]

    def rename_blob(self, blob, new_name):
        self.files[new_name] = self.files.pop(blob.name)
        self.content_types[new_name] = self.content_types.pop(blob.name, None)

    def under(self, prefix: str) -> list[str]:
        return sorted(name for name in self.files if name.startswith(prefix))


class FakeBlob:
    def __init__(self, storage: FakeStorage, name: str):
        self.storage, self.name = storage, name

    def upload_from_string(self, data, content_type=None, if_generation_match=None):
        if self.storage.fail:
            raise RuntimeError("bucket unavailable")
        if if_generation_match == 0 and self.name in self.storage.files:
            raise Conflict(self.name)
        self.storage.files[self.name] = data
        self.storage.content_types[self.name] = content_type

    def download_as_text(self):
        if self.name in self.storage.unreadable:
            raise RuntimeError("download failed")
        return self.storage.files[self.name]
