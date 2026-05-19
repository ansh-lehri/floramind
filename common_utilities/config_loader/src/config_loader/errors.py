"""Error types for config_loader."""


class ConfigError(Exception):
    """Base exception for all config loader errors."""


class SourceError(ConfigError):
    """Raised when a source cannot be loaded."""


class ParseError(ConfigError):
    """Raised when content parsing fails."""


class MergeError(ConfigError):
    """Raised when merging config documents fails."""


class ResolutionError(ConfigError):
    """Raised when dynamic placeholder resolution fails."""


class ValidationError(ConfigError):
    """Raised when validator callback rejects config."""


class BindError(ConfigError):
    """Raised when decoding/binding to typed models fails."""


class WatchError(ConfigError):
    """Raised when watcher setup/execution fails."""
