from rest_framework.views import exception_handler


def api_exception_handler(exc, context):  # type: ignore[no-untyped-def]
    response = exception_handler(exc, context)
    if response is None:
        return response
    detail = getattr(exc, "detail", response.data)
    payload = {
        "error": {
            "code": getattr(exc, "default_code", "error"),
            "message": str(detail),
            "details": response.data,
        }
    }
    response.data = payload
    return response
