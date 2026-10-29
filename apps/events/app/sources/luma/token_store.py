"""Where the SeatAll Luma account's sign-in is saved when the service runs on Cloud Run (LUMA_TOKEN_STORE=gcp).

Cloud Run's disk is wiped on restart, so a file under .luma_tokens would lose the sign-in. In the cloud the whole saved sign-in
(FastMCP's token and client entries) is one JSON secret in Secret Manager, `LUMA_OAUTH`; FastMCP renews the access token with
the refresh token and this store writes the renewed token back as a new secret version. Locally it stays a file store.

The secret must exist before the first write (creating it, and giving the service account Secret Accessor and Secret Version
Adder on it, is a GCP change that needs approval). The sign-in itself is still done once, in a browser, on a laptop:
`LUMA_TOKEN_STORE=gcp python -m scripts.luma_authorize` then saves it straight into the secret.
"""

import asyncio
import json
import os
from collections.abc import Sequence

from key_value.aio._utils.managed_entry import ManagedEntry
from key_value.aio._utils.serialization import BasicSerializationAdapter
from key_value.aio.stores.base import BaseStore
from typing_extensions import override

DEFAULT_SECRET = "LUMA_OAUTH"
_SEP = "\x1f"


class LumaTokenStoreError(Exception):
    """The saved sign-in could not be read or written (the message never contains a token)."""


class SecretManagerStore(BaseStore):
    def __init__(self, secret: str | None = None, client=None, project: str | None = None):
        super().__init__(stable_api=True)
        self.secret = secret or os.getenv("LUMA_TOKEN_SECRET", DEFAULT_SECRET)
        self._client, self._project = client, project
        self._adapter = BasicSerializationAdapter()

    def _sm(self):
        if self._client is None:
            from google.cloud import secretmanager
            self._client = secretmanager.SecretManagerServiceClient()
        return self._client

    def _name(self) -> str:
        if self._project is None:
            from app.secrets import _project
            self._project = _project()
        return f"projects/{self._project}/secrets/{self.secret}"

    # Blocking Secret Manager calls run in a thread so they never stall FastMCP's event loop.
    def _read(self) -> dict[str, str]:
        try:
            response = self._sm().access_secret_version(request={"name": f"{self._name()}/versions/latest"})
        except Exception as exc:
            if type(exc).__name__ in ("NotFound", "FailedPrecondition"):          # no secret or no version yet: nothing saved
                return {}
            raise LumaTokenStoreError(f"could not read secret {self.secret} ({type(exc).__name__}): check the Secret Accessor role") from None
        return json.loads(response.payload.data.decode() or "{}")

    def _write(self, data: dict[str, str]) -> None:
        try:
            self._sm().add_secret_version(request={"parent": self._name(), "payload": {"data": json.dumps(data).encode()}})
        except Exception as exc:
            raise LumaTokenStoreError(f"could not save the sign-in to secret {self.secret} ({type(exc).__name__}): "
                                      "the secret must exist and the account needs Secret Version Adder") from None

    @staticmethod
    def _key(collection: str, key: str) -> str:
        return f"{collection}{_SEP}{key}"

    @override
    async def _get_managed_entry(self, *, collection: str, key: str) -> ManagedEntry | None:
        raw = (await asyncio.to_thread(self._read)).get(self._key(collection, key))
        return None if raw is None else self._adapter.load_json(json_str=raw)

    @override
    async def _put_managed_entry(self, *, collection: str, key: str, managed_entry: ManagedEntry) -> None:
        def update():
            data = self._read()
            data[self._key(collection, key)] = self._adapter.dump_json(entry=managed_entry)
            self._write(data)
        await asyncio.to_thread(update)

    @override
    async def _delete_managed_entry(self, *, key: str, collection: str) -> bool:
        def update():
            data = self._read()
            if data.pop(self._key(collection, key), None) is None:
                return False
            self._write(data)
            return True
        return await asyncio.to_thread(update)

    @override
    async def _get_managed_entries(self, *, collection: str, keys: Sequence[str]) -> list[ManagedEntry | None]:
        data = await asyncio.to_thread(self._read)
        return [None if (raw := data.get(self._key(collection, k))) is None else self._adapter.load_json(json_str=raw) for k in keys]
