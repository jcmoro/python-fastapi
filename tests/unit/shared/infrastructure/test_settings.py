import pytest
from pydantic import ValidationError

from shared.infrastructure.settings import Settings


class TestRagTopK:
    def test_r4_accepts_up_to_the_hnsw_default_ef_search(self) -> None:
        assert Settings(rag_top_k=40).rag_top_k == 40

    def test_r4_rejects_more_than_the_hnsw_default_ef_search(self) -> None:
        with pytest.raises(ValidationError, match="rag_top_k"):
            Settings(rag_top_k=41)


class TestSelectorMaxTokens:
    def test_cr6_the_assessor_has_its_own_output_limit(self) -> None:
        assert Settings().selector_max_tokens == 1024


class TestJwtSecret:
    def test_an_empty_secret_means_authentication_is_not_configured(self) -> None:
        assert Settings(jwt_secret="").jwt_secret is None

    def test_a_short_secret_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="jwt_secret"):
            Settings(jwt_secret="too-short")

    def test_auth_clients_are_read_from_json(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(
            "AUTH_CLIENTS",
            '[{"client_id": "a", "client_secret": "s", "scopes": ["assistant:ask"]}]',
        )

        [client] = Settings().auth_clients

        assert client.client_id == "a" and client.scopes == ["assistant:ask"]
        assert client.client_secret.get_secret_value() == "s"
