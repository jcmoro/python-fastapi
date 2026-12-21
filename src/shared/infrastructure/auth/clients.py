import hmac
from collections.abc import Sequence

from shared.infrastructure.settings import AuthClientSettings


def authenticate(
    clients: Sequence[AuthClientSettings], client_id: str, client_secret: str
) -> AuthClientSettings | None:
    for client in clients:
        if client.client_id != client_id:
            continue
        expected = client.client_secret.get_secret_value().encode()
        return client if hmac.compare_digest(expected, client_secret.encode()) else None
    return None
