from dataclasses import dataclass
import re


_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~-]{0,127}$")


class RecognitionError(ValueError):
    """The request violates the recognition lifecycle contract."""


class RecognitionConflict(RecognitionError):
    """The requested write is based on stale state or invalid provenance."""


@dataclass(frozen=True, slots=True)
class WorkScope:
    user_id: str
    project_id: str | None = None

    def __post_init__(self) -> None:
        _segment("user_id", self.user_id)
        if self.project_id is not None:
            _segment("project_id", self.project_id)

    @property
    def key(self) -> str:
        return f"{self.user_id}~{self.project_id or 'personal'}"


def _segment(label: str, value: object) -> None:
    if not isinstance(value, str) or not _SAFE.fullmatch(value):
        raise RecognitionError(f"{label} is invalid")
