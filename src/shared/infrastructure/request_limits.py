MAX_BODY_BYTES = 64 * 1024

BODY_LIMIT_RESPONSES: dict[int | str, dict[str, object]] = {
    413: {"description": f"The request body exceeds {MAX_BODY_BYTES} bytes."},
}
