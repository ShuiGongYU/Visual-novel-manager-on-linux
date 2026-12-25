from enum import Enum
from typing import Iterable

from core.log_redaction import redact_secrets


class AccountErrorKind(str, Enum):
    """账号与同步错误分类。"""

    NOT_LOGGED_IN = "not_logged_in"
    INVALID_TOKEN = "invalid_token"
    INSUFFICIENT_PERMISSION = "insufficient_permission"
    RATE_LIMITED = "rate_limited"
    NETWORK = "network"
    NOT_COLLECTED = "not_collected"
    OAUTH_DENIED = "oauth_denied"
    OAUTH_TIMEOUT = "oauth_timeout"
    OAUTH_CANCELLED = "oauth_cancelled"
    PORT_IN_USE = "port_in_use"
    STATE_MISMATCH = "state_mismatch"
    UNAVAILABLE = "unavailable"
    REMOTE_CHANGED = "remote_changed"
    NO_ID = "no_id"
    UNKNOWN = "unknown"


class AccountError(Exception):
    """带错误分类的账号/同步异常，构造时自动剔除传入的敏感值。"""

    def __init__(
        self,
        kind: AccountErrorKind,
        message: str = "",
        *,
        missing_permissions: tuple[str, ...] = (),
        secrets: Iterable[str] = (),
        status_code: int | None = None,
    ) -> None:
        self.kind = kind
        self.missing_permissions = tuple(missing_permissions)
        self.status_code = status_code
        safe_message = redact_secrets(message or kind.value, secrets)
        super().__init__(safe_message)
        self.message = safe_message
