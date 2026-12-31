"""Lifecycle contract shared by every driver base class."""

from __future__ import annotations

import abc


class DriverBase(abc.ABC):
    """Base for all driver ABCs. Concrete drivers own their transport and implement ``open`` and ``close``."""

    @abc.abstractmethod
    def open(self) -> None:
        """Open the underlying transport and do any one-shot instrument setup."""

    @abc.abstractmethod
    def close(self) -> None:
        """Close the underlying transport. Idempotent."""
