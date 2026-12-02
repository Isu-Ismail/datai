"""Thread-safe ContextVar proxy for per-user / per-profile runtime isolation."""

from typing import Any, Callable, Generic, TypeVar

T = TypeVar("T")


class ContextProxy(Generic[T]):
    """Transparently delegates attribute access/mutation to the current ContextVar target."""

    def __init__(self, getter: Callable[[], T]) -> None:
        object.__setattr__(self, "_getter", getter)

    def _target(self) -> T:
        return object.__getattribute__(self, "_getter")()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._target(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._target(), name, value)

    def __delattr__(self, name: str) -> None:
        delattr(self._target(), name)

    def __bool__(self) -> bool:
        return bool(self._target())

    def __repr__(self) -> str:
        return repr(self._target())
