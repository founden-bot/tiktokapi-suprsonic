"""Exceptions mirroring TikTokApi failure modes plus Suprsonic key and credit errors."""

from __future__ import annotations


class TikTokException(Exception):
    """Base exception for tiktokapi-suprsonic."""


class EmptyResponseException(TikTokException):
    """Raised when TikTok media is unavailable, private, or cannot be delivered."""

    def __init__(self, message: str, status: int | None = None, payment_url: str | None = None):
        super().__init__(message)
        self.status = status
        self.payment_url = payment_url


class ConnectionException(TikTokException):
    """Raised when the Suprsonic API or media download cannot be reached."""


class NoKey(TikTokException):
    """Raised when SUPRSONIC_API_KEY is missing."""


class InsufficientCredits(EmptyResponseException):
    """Raised when the Suprsonic account has too few credits (HTTP 402)."""


class NotReady(ConnectionException):
    """Raised when a long media job does not finish within the wait window."""
