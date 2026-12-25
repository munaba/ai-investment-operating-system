from __future__ import annotations
 
import math
import os
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional
 
from dotenv import load_dotenv
 
from .exceptions import ConfigurationError
 
_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on", "y"})
_FALSY_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off", "n"})
 
 
class Config:
    """Reads settings from the environment and the ``.env`` file. There is one shared instance, so
    ``env_file`` only counts the first time.

    A variable that is already set in the environment wins over ``.env``, until ``reload()``.
    """
 
    _instance: Optional["Config"] = None
    _lock: Lock = Lock()
    _initialized: bool = False
 
    def __new__(cls, env_file: str = ".env") -> "Config":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance
 
    def __init__(self, env_file: str = ".env") -> None:
        if self._initialized:
            return
        self.env_file: Path = Path(env_file)
        self._load_environment()
        self._initialized = True
 
    def _load_environment(self) -> None:
        """Without a ``.env`` in the working directory, python-dotenv searches from this file's
        folder upward, so the project's own ``.env`` is still found."""
        if self.env_file.exists():
            load_dotenv(dotenv_path=self.env_file, override=False)
        else:
            load_dotenv(override=False)
 
    def reload(self) -> None:
        """Read ``.env`` again. This time the file wins over variables that are already set."""
        if self.env_file.exists():
            load_dotenv(dotenv_path=self.env_file, override=True)
        else:
            load_dotenv(override=True)
 
    def get(self, key: str, default: Any = None) -> Any:
        return os.getenv(key, default)
 
    def get_str(self, key: str, default: Optional[str] = None) -> Optional[str]:
        value = os.getenv(key)
        return value if value is not None else default
 
    def get_bool(self, key: str, default: bool = False) -> bool:
        """Accepts 1/0, true/false, yes/no, on/off and y/n in any case. Anything else raises
        ``ConfigurationError``, also an empty value."""
        value = os.getenv(key)
        if value is None:
            return default
 
        normalized = value.strip().lower()
        if normalized in _TRUTHY_VALUES:
            return True
        if normalized in _FALSY_VALUES:
            return False
        raise ConfigurationError(
            f"Environment variable '{key}' is not a valid boolean: {value!r}"
        )
 
    def get_int(self, key: str, default: int = 0) -> int:
        """Raises ``ConfigurationError`` when the value is set but not an integer, or empty."""
        value = os.getenv(key)
        if value is None:
            return default
        try:
            return int(value.strip())
        except ValueError as exc:
            raise ConfigurationError(
                f"Environment variable '{key}' is not a valid integer: {value!r}"
            ) from exc
 
    def get_float(self, key: str, default: float = 0.0) -> float:
        """Like ``get_int``. ``nan`` and ``inf`` are errors too."""
        value = os.getenv(key)
        if value is None:
            return default
        try:
            number = float(value.strip())
            if not math.isfinite(number):  # "nan" compares false with everything: a limit of nan is no limit
                raise ValueError(value)
            return number
        except ValueError as exc:
            raise ConfigurationError(
                f"Environment variable '{key}' is not a valid float: {value!r}"
            ) from exc

    def as_dict(self, keys: List[str]) -> Dict[str, Optional[str]]:
        """The raw values, ``None`` when unset. Do not use it to log secrets."""
        return {key: os.getenv(key) for key in keys}
 
config: Config = Config()