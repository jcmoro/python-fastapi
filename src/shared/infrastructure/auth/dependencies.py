from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.openapi.models import OAuthFlowClientCredentials, OAuthFlows
from fastapi.security import OAuth2, SecurityScopes

from shared.domain.errors import ServiceUnavailableError
from shared.infrastructure.auth.rate_limit import SlidingWindowRateLimiter
from shared.infrastructure.auth.tokens import InvalidTokenError, Principal, TokenService
from shared.infrastructure.settings import Settings, get_settings

CATALOG_WRITE = "catalog:write"
ASSISTANT_ASK = "assistant:ask"
SCOPES = {
    CATALOG_WRITE: "Create, update and delete catalog products.",
    ASSISTANT_ASK: "Ask the catalog assistant.",
}
TOKEN_URL = "/auth/token"

oauth2_scheme = OAuth2(
    flows=OAuthFlows(
        clientCredentials=OAuthFlowClientCredentials(tokenUrl=TOKEN_URL, scopes=SCOPES)
    ),
    scheme_name="OAuth2ClientCredentials",
    auto_error=False,
)

AUTH_RESPONSES: dict[int | str, dict[str, object]] = {
    401: {"description": "Missing, invalid or expired access token."},
    403: {"description": "The access token lacks the required scope."},
    503: {"description": "Authentication is not configured."},
}


def token_service_from(settings: Settings) -> TokenService:
    if settings.jwt_secret is None:
        raise ServiceUnavailableError("authentication is not configured")
    return TokenService(
        secret=settings.jwt_secret.get_secret_value(),
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        ttl_s=settings.jwt_ttl_s,
    )


def get_token_service() -> TokenService:
    return token_service_from(get_settings())


async def current_principal(
    security_scopes: SecurityScopes,
    tokens: Annotated[TokenService, Depends(get_token_service)],
    authorization: Annotated[str | None, Depends(oauth2_scheme)],
) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized()
    try:
        principal = tokens.verify(token)
    except InvalidTokenError:
        raise _unauthorized() from None
    if not set(security_scopes.scopes) <= principal.scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The access token lacks the required scope.",
            headers={
                "WWW-Authenticate": (
                    f'Bearer error="insufficient_scope", scope="{security_scopes.scope_str}"'
                )
            },
        )
    return principal


def get_assistant_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    limiter: SlidingWindowRateLimiter = request.app.state.assistant_rate_limiter
    return limiter


def get_token_failure_limiter(request: Request) -> SlidingWindowRateLimiter:
    limiter: SlidingWindowRateLimiter = request.app.state.token_failure_limiter
    return limiter


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing, invalid or expired access token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
