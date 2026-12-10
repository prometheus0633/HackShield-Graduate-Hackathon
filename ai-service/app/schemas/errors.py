class ServiceError(Exception):
    def __init__(self, code, message, status_code=None, retryable=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
