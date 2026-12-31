from contexts.assistant.application.dtos import SearchProductsQuery, SourceDTO
from contexts.assistant.domain.ports.document_search import DocumentSearch
from contexts.assistant.domain.ports.embedding_client import EmbeddingClient
from contexts.assistant.domain.question import Question


class SearchProducts:
    def __init__(self, embedding_client: EmbeddingClient, document_search: DocumentSearch) -> None:
        self._embedding_client = embedding_client
        self._document_search = document_search

    async def execute(self, query: SearchProductsQuery) -> tuple[SourceDTO, ...]:
        question = Question.create(query.question)
        [embedding] = await self._embedding_client.embed([question.text])
        documents = await self._document_search.search(embedding, query.limit)
        return tuple(SourceDTO.from_retrieved(document) for document in documents)
