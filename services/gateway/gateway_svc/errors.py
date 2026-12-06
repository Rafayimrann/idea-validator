"""Domain errors raised by the service layer; routes translate them to HTTP status codes."""


class DomainError(Exception):
    status = 400


class NotFoundError(DomainError):
    status = 404


class ConflictError(DomainError):
    status = 409


class UnauthorizedError(DomainError):
    status = 401


class InvalidInputError(DomainError):
    status = 422
