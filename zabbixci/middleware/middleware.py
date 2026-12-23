from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from typing import Protocol

from zabbixci.results import RunResult

NextCall = Callable[[], Awaitable[RunResult]]


class Middleware(Protocol):
    """
    Layer around a ZabbixCI run, used by the user interface to act on its outcome.

    Implementations must return the result of `call_next` and let its exceptions through.
    """

    async def __call__(self, action: str, call_next: NextCall) -> RunResult: ...


async def apply_middleware(
    action: str, run: NextCall, middlewares: Sequence[Middleware]
) -> RunResult:
    """
    Run an action wrapped in middlewares, the first middleware is the outermost layer
    """
    call = run

    for middleware in reversed(middlewares):
        call = partial(middleware, action, call)

    return await call()
