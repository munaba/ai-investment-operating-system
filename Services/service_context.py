from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class ServiceContext:
    """The input of one service call.

    Attributes:
        agent_name: Name of the caller.
        provider_name: Free label; no service reads it.
        request_id: Id that links the log lines of one request.
        user_input: Text of the user, or an empty string.
        metadata: The parameters of the service, see ``MetadataKeys``.
    """

    agent_name: str
    provider_name: str
    request_id: str
    user_input: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def get_metadata(self, key: str, default: Optional[Any] = None) -> Any:
        return self.metadata.get(key, default)
