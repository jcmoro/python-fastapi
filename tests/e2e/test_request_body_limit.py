import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from main import create_app

OVERSIZED_BODY = b"x" * (64 * 1024 + 1)
FORM = "application/x-www-form-urlencoded"
BODY_ROUTES = [
    ("POST", "/auth/token", FORM),
    ("POST", "/products", "application/json"),
    ("PATCH", "/products/{product_id}", "application/json"),
    ("POST", "/assistant/ask", "application/json"),
]


@pytest.mark.parametrize(("method", "path", "content_type"), BODY_ROUTES)
def test_an_oversized_body_without_a_token_is_413(
    client: TestClient, method: str, path: str, content_type: str
) -> None:
    response = client.request(
        method,
        path.format(product_id=UUID(int=1)),
        content=OVERSIZED_BODY,
        headers={"Content-Type": content_type},
    )

    assert response.status_code == 413


def test_the_longest_question_fits_even_when_every_character_is_escaped(
    client: TestClient, bearer_headers: dict[str, str]
) -> None:
    escaped = json.dumps({"question": "\U0001f600" * 1001})

    response = client.post(
        "/assistant/ask",
        content=escaped,
        headers={**bearer_headers, "Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_openapi_documents_the_413_only_on_routes_with_a_body() -> None:
    documented = {
        (method.upper(), path)
        for path, operations in create_app().openapi()["paths"].items()
        for method, operation in operations.items()
        if "413" in operation["responses"]
    }

    assert documented == {(method, path) for method, path, _ in BODY_ROUTES}
