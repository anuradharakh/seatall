"""Muse's inbox in a Cloud Storage bucket (MUSE_INBOX=gcs; docs/events/MUSE_HOSTING_PLAN.md).

On Cloud Run, before Cloud SQL, the webhook can't reach a database: each delivery that passes the token and size checks
is saved as one file, `muse/inbox/<UTC time>-<8 hex>.json`, so names sort in the order they arrived. `muse-pull` loads
the files into Postgres later with the same code the webhook uses in `db` mode, and moves each one to `muse/done/`.
A name below is the file's stem (the delivery id the webhook answered with), without the folder or `.json`.
"""

import json
import secrets
from datetime import datetime, timezone

INBOX = "muse/inbox/"
DONE = "muse/done/"


def file_name(received_at: datetime) -> str:
    """The delivery's id and file name stem: its UTC receive time, then a random suffix (two in one second never clash)."""
    return f"{received_at.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


def file_body(received_at: datetime, meta: dict, raw: bytes) -> str:
    return json.dumps({
        "received_at": received_at.astimezone(timezone.utc).isoformat(),
        "content_type": meta.get("content_type"),
        "user_agent": meta.get("user_agent"),
        "raw_body": raw.decode("utf-8", errors="replace"),
    })


class GcsInbox:
    def __init__(self, bucket: str, client=None):
        if client is None:
            from google.cloud import storage                 # only in gcs mode: db mode never needs the library
            client = storage.Client()
        self._bucket = client.bucket(bucket)

    def save(self, name: str, body: str) -> None:
        """Write one delivery. if_generation_match=0: never overwrite a file that is already there."""
        self._bucket.blob(f"{INBOX}{name}.json").upload_from_string(body, content_type="application/json", if_generation_match=0)

    def waiting(self) -> list[str]:
        """The deliveries still in the inbox, oldest first."""
        names = (blob.name for blob in self._bucket.list_blobs(prefix=INBOX))
        return sorted(name[len(INBOX):-len(".json")] for name in names if name.endswith(".json"))

    def read(self, name: str) -> dict:
        return json.loads(self._bucket.blob(f"{INBOX}{name}.json").download_as_text())

    def done(self, name: str) -> None:
        """Move a loaded delivery out of the inbox (kept 90 days in `done/` by the bucket's lifecycle rule)."""
        self._bucket.rename_blob(self._bucket.blob(f"{INBOX}{name}.json"), f"{DONE}{name}.json")
