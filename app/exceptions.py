from functools import wraps

from fastapi.responses import JSONResponse


def swallow(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LookupError as exc:
            return JSONResponse(status_code=404, content={"detail": str(exc)})
        except (ValueError, TypeError) as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc)})

    return inner
