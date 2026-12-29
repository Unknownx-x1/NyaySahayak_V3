"""Provider-independent embedding interface (stdlib + httpx only, no new dependencies).

Resolution returns (provider|None, model_id, dim). provider None means embeddings are
unavailable: callers MUST use keyword/structured retrieval instead of failing, and must
never store fake vectors. Vector search always prefilters on (model, dim) so a model
change can never silently mix incompatible embedding spaces.
"""
import httpx

DEFAULT_DIMS = {
    "openai:text-embedding-3-small": 1536,
    "openai:text-embedding-3-large": 3072,
    "openai:text-embedding-ada-002": 1536,
    "gemini:text-embedding-004": 768,
    "ollama:nomic-embed-text": 768,
}


class EmbeddingError(Exception):
    pass


class EmbeddingUnavailable(EmbeddingError):
    pass


class EmbeddingProvider:
    name = "base"

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class OpenAIEmbeddingProvider(EmbeddingProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str = "", timeout_s: int = 60):
        if not api_key:
            raise EmbeddingUnavailable("EMBEDDING_API_KEY is not set")
        self.model = model or "text-embedding-3-small"
        self.client = httpx.Client(base_url=(base_url or "https://api.openai.com/v1").rstrip("/"), timeout=timeout_s,
                                   headers={"Authorization": f"Bearer {api_key}"})

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            out: list[list[float]] = []
            for i in range(0, len(texts), 100):
                r = self.client.post("/embeddings", json={"model": self.model, "input": texts[i:i + 100]})
                r.raise_for_status()
                out.extend([d["embedding"] for d in r.json()["data"]])
            return out
        except httpx.TimeoutException as e:
            raise EmbeddingError(f"OpenAI embeddings timed out: {e}") from e
        except Exception as e:
            raise EmbeddingError(f"OpenAI embeddings error: {e}") from e


class GeminiEmbeddingProvider(EmbeddingProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_s: int = 60):
        if not api_key:
            raise EmbeddingUnavailable("EMBEDDING_API_KEY is not set")
        self.model = model or "text-embedding-004"
        self.key = api_key
        self.client = httpx.Client(timeout=timeout_s)

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            out = []
            for t in texts:
                r = self.client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent",
                    params={"key": self.key}, json={"content": {"parts": [{"text": t}]}})
                r.raise_for_status()
                out.append(r.json()["embedding"]["values"])
            return out
        except httpx.TimeoutException as e:
            raise EmbeddingError(f"Gemini embeddings timed out: {e}") from e
        except Exception as e:
            raise EmbeddingError(f"Gemini embeddings error: {e}") from e


class OllamaEmbeddingProvider(EmbeddingProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout_s: int = 120):
        self.base = (base_url or "http://localhost:11434").rstrip("/")
        self.model = model or "nomic-embed-text"
        self.client = httpx.Client(timeout=timeout_s)

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            out = []
            for t in texts:
                r = self.client.post(f"{self.base}/api/embed", json={"model": self.model, "input": t})
                r.raise_for_status()
                out.append(r.json()["embeddings"][0])
            return out
        except httpx.TimeoutException as e:
            raise EmbeddingError(f"Ollama embeddings timed out: {e}") from e
        except Exception as e:
            raise EmbeddingError(f"Ollama embeddings error: {e}") from e


def resolve_embedding():
    """Returns (provider|None, model_id, dim). Never raises: unconfigured/invalid
    providers resolve to (None, 'none', 0) so retrieval degrades to keyword search."""
    from app.core.config import get_settings
    s = get_settings()
    name = (s.embedding_provider or "stub").lower()
    if name == "stub":
        return None, "none", 0
    model_short = s.embedding_model or ""
    try:
        if name == "openai":
            p = OpenAIEmbeddingProvider(s.embedding_api_key, model_short)
            mid = f"openai:{p.model}"
        elif name == "gemini":
            p = GeminiEmbeddingProvider(s.embedding_api_key, model_short)
            mid = f"gemini:{p.model}"
        elif name == "ollama":
            p = OllamaEmbeddingProvider(s.embedding_base_url, model_short)
            mid = f"ollama:{p.model}"
        else:
            return None, "none", 0
    except EmbeddingUnavailable:
        return None, "none", 0
    dim = s.embedding_dim or DEFAULT_DIMS.get(mid, 0)
    if not dim:
        return None, "none", 0  # unknown model with no explicit EMBEDDING_DIM: refuse, never guess
    return p, mid, dim
