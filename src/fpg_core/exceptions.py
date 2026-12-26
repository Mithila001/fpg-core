"""Shared exception contracts for FPG Core features."""


class CoreError(Exception):
    """Base class for errors raised by FPG Core."""


class InvalidInputError(CoreError):
    """A request or supplied domain value violates a feature contract."""


class InvalidConfigurationError(CoreError):
    """A supplied feature configuration is invalid or inconsistent."""


class ExecutionError(CoreError):
    """A feature could not complete because execution failed."""
