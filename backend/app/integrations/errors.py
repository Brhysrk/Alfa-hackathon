class SourceError(Exception):
    """Источник не вернул данные. retryable показывает, есть ли смысл повторить запрос."""
    code = "error"
    retryable = False


class SourceTimeout(SourceError):
    code = "timeout"
    retryable = True


class SourceUnavailable(SourceError):
    code = "unavailable"
    retryable = True


class SourceNotFound(SourceError):
    code = "not_found"
    retryable = False
