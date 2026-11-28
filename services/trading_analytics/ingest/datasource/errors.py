class SourceError(Exception):
    """A source failed with an error, timeout, or rate limit, so the caller falls back."""


class SourceDisabledError(SourceError):
    """The source is not configured, for example Tushare without a token."""
