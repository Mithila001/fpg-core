from __future__ import annotations

from ..domain import BuildableSpaceErrorCode


from ..exceptions import CoreError


class BuildableLandError(CoreError):
    def __init__(
        self,
        code: BuildableSpaceErrorCode,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
