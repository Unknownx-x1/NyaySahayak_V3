"""Provider-independent interfaces (Phase 0 stubs - no AI workflows yet)."""
from abc import ABC, abstractmethod


class LLMProvider(ABC):
    @abstractmethod
    def complete(self, prompt: str) -> str: ...

class EmbeddingProvider(ABC):
    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...

class OCRProvider(ABC):
    @abstractmethod
    def extract_text(self, file_bytes: bytes) -> str: ...

class DocumentStorage(ABC):
    @abstractmethod
    def put(self, key: str, data: bytes) -> str: ...
    @abstractmethod
    def get(self, key: str) -> bytes: ...

class Retriever(ABC):
    @abstractmethod
    def search(self, query: str, limit: int = 10) -> list[dict]: ...
