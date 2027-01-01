"""Centralized object-storage boundary.

Business logic should call this service rather than using an R2 SDK directly.
Implement the provider operations here and enforce authorization in the API
before calling storage methods.
"""

from abc import ABC, abstractmethod


class StorageService(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get(self, key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    async def delete(self, key: str) -> None:
        raise NotImplementedError
