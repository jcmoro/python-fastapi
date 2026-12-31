from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from shared.infrastructure.auth.clients import authenticate
from shared.infrastructure.auth.dependencies import (
    TOKEN_URL,
    get_token_failure_limiter,
    get_token_service,
)
from shared.infrastructure.auth.rate_limit import SlidingWindowRateLimiter
from shared.infrastructure.auth.tokens import TokenService
from shared.infrastructure.request_limits import BODY_LIMIT_RESPONSES
from shared.infrastructure.settings import get_settings

router = APIRouter(tags=["auth"])


class TokenResponse(BaseModel):
    access_token: str = Field(..., description="Signed JWT to send as `Authorization: Bearer`.")
    token_type: Literal["bearer"] = Field(..., description="Always `bearer`.")
    expires_in: int = Field(..., description="Seconds until the token expires.")
    scope: str = Field(..., description="Granted scopes, separated by spaces.")


class TokenError(BaseModel):
    error: Literal["invalid_client", "unsupported_grant_type", "invalid_scope", "slow_down"]
    error_description: str


@router.post(
    TOKEN_URL,
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Issue an access token",
    description=(
        "OAuth2 client credentials grant (RFC 6749, section 4.4). Send `grant_type`, "
        "`client_id`, `client_secret` and, optionally, `scope` as a form. Without `scope`, "
        "the token carries every scope the client is allowed. After too many wrong secrets "
        "in a minute, the client gets 429 until the window ends, even with the right secret."
    ),
    responses={
        **BODY_LIMIT_RESPONSES,
        400: {"model": TokenError, "description": "Unsupported grant type or scope."},
        401: {"model": TokenError, "description": "Unknown client or wrong secret."},
        429: {
            "model": TokenError,
            "description": "Too many wrong secrets for this client; see Retry-After.",
        },
        503: {"description": "Authentication is not configured."},
    },
)
async def issue_token(
    *,
    response: Response,
    tokens: Annotated[TokenService, Depends(get_token_service)],
    failures: Annotated[SlidingWindowRateLimiter, Depends(get_token_failure_limiter)],
    grant_type: Annotated[str, Form()],
    client_id: Annotated[str, Form()],
    client_secret: Annotated[str, Form()],
    scope: Annotated[str | None, Form()] = None,
) -> TokenResponse | JSONResponse:
    if grant_type != "client_credentials":
        return _error(400, "unsupported_grant_type", "Only client_credentials is supported.")
    retry_after = failures.retry_after(client_id)
    if retry_after is not None:
        return _error(
            429,
            "slow_down",
            "Too many wrong secrets for this client; retry later.",
            {"Retry-After": str(retry_after)},
        )
    clients = get_settings().auth_clients
    client = authenticate(clients, client_id, client_secret)
    if client is None:
        if any(known.client_id == client_id for known in clients):
            failures.hit(client_id)
        return _error(401, "invalid_client", "Unknown client or wrong secret.")
    requested = scope.split() if scope else client.scopes
    if not set(requested) <= set(client.scopes):
        return _error(400, "invalid_scope", "The client is not allowed that scope.")
    issued = tokens.issue(client.client_id, requested)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=issued.access_token,
        token_type="bearer",
        expires_in=issued.expires_in,
        scope=" ".join(issued.scopes),
    )


def _error(
    status_code: int, error: str, description: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "error_description": description},
        headers={"Cache-Control": "no-store", **(headers or {})},
    )
