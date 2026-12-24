from dataclasses import dataclass, field


@dataclass
class DomainError(Exception):
    status: int
    code: str
    message: str
    details: dict[str, str] = field(default_factory=dict)
    retry_after: int | None = None
