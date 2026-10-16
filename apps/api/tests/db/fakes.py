"""Shared test doubles for the memory tests."""

import hashlib
import math

from langchain_core.embeddings import Embeddings

from app.memory import store as store_mod


class WordEmbeddings(Embeddings):
    """Bag of words hashed into 768 dims, normalized: cosine similarity = how many words two texts share."""

    def _vec(self, content: str) -> list[float]:
        v = [0.0] * store_mod.DIMS
        for word in "".join(c if c.isalnum() else " " for c in content.lower()).split():
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % store_mod.DIMS] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, query):
        return self._vec(query)


def fresh_store(url: str):
    """A store on the test database with no notes left over from other test modules."""
    import psycopg

    store_mod.setup_store(url)
    with psycopg.connect(store_mod._conninfo(url), autocommit=True) as conn:
        conn.execute("DELETE FROM langgraph.store_vectors")
        conn.execute("DELETE FROM langgraph.store")
    return store_mod.make_store(url, embed=WordEmbeddings())
