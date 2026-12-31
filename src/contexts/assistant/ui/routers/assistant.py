from typing import Annotated

from fastapi import APIRouter, Depends, status

from contexts.assistant.application.dtos import AskCommand
from contexts.assistant.application.use_cases.ask_assistant import AskAssistant
from contexts.assistant.ui.dependencies import get_ask_assistant_use_case, rate_limited_asker
from contexts.assistant.ui.schemas import AnswerResponse, AskRequest
from shared.infrastructure.auth.dependencies import AUTH_RESPONSES
from shared.infrastructure.request_limits import BODY_LIMIT_RESPONSES

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post(
    "/ask",
    response_model=AnswerResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask the assistant",
    description=(
        "Retrieves the catalog products most similar to the question and answers with the "
        "configured LLM, returning them as `sources`. If the LLM is unavailable, answers 200 "
        "with the retrieved products and `fallback_used=true`."
    ),
    dependencies=[Depends(rate_limited_asker)],
    responses={
        **AUTH_RESPONSES,
        **BODY_LIMIT_RESPONSES,
        422: {"description": "Invalid question."},
        429: {"description": "Too many questions for this client; see Retry-After."},
    },
)
async def ask_endpoint(
    body: AskRequest,
    use_case: Annotated[AskAssistant, Depends(get_ask_assistant_use_case)],
) -> AnswerResponse:
    dto = await use_case.execute(AskCommand(question=body.question))
    return AnswerResponse.from_dto(dto)
