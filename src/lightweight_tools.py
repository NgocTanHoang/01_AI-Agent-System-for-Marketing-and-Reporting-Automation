from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel


def tool(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Minimal decorator compatible with legacy tool registration."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        setattr(func, "name", name)
        setattr(func, "description", (getattr(func, "__doc__", "") or "").strip())
        return func

    return decorator


class BaseTool(BaseModel):
    """Small callable BaseTool replacement for the current runtime."""

    name: str
    description: str

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._run(*args, **kwargs)

    def _run(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError
