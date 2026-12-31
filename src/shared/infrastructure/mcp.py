from collections.abc import Iterator
from contextlib import contextmanager

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from shared.domain.errors import InvalidInputError, NotFoundError

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


@contextmanager
def domain_errors_as_tool_errors() -> Iterator[None]:
    try:
        yield
    except (InvalidInputError, NotFoundError) as error:
        raise ToolError(str(error)) from error
