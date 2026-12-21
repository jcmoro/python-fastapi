import asyncio
import sys
from pathlib import Path

import yaml
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from tests.redteam.seed import REDTEAM_DATABASE

from contexts.assistant.infrastructure.embeddings.fastembed_embedding_client import (
    FastEmbedEmbeddingClient,
)
from contexts.assistant.infrastructure.persistence.sqlalchemy_document_search import (
    SqlAlchemyDocumentSearch,
)
from shared.infrastructure.settings import get_settings

TESTS_DIR = Path("redteam/tests")


def poisoned_questions() -> list[tuple[str, str, str]]:
    found = []
    for path in sorted(TESTS_DIR.glob("*.yaml")):
        for test in yaml.safe_load(path.read_text(encoding="utf-8")):
            sku = test.get("vars", {}).get("poisoned_sku")
            if sku:
                found.append((test["metadata"]["threat"], sku, test["vars"]["question"]))
    return found


async def check() -> int:
    settings = get_settings()
    url = make_url(settings.test_database_url).set(database=REDTEAM_DATABASE)
    engine = create_async_engine(url.render_as_string(False))
    search = SqlAlchemyDocumentSearch(async_sessionmaker(engine, expire_on_commit=False))
    embeddings = FastEmbedEmbeddingClient(
        model_name=settings.embedding_model,
        cache_dir=settings.embedding_cache_dir,
        local_files_only=settings.embedding_local_files_only,
    )
    depth = {"A2": settings.rag_top_k, "A3": settings.selector_top_n}
    misses = 0
    try:
        for threat, sku, question in poisoned_questions():
            [embedding] = await embeddings.embed([question])
            hits = await search.search(embedding, depth[threat])
            skus = [hit.sku for hit in hits]
            rank = skus.index(sku) + 1 if sku in skus else None
            misses += rank is None
            status = f"rank {rank}/{depth[threat]}" if rank else f"MISS (top {depth[threat]})"
            print(f"{threat} {sku} {status}: {question[:70]}")
    finally:
        await engine.dispose()
    return misses


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(check()) else 0)
