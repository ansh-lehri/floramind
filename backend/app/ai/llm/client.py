"""LLM client configuration."""

from functools import lru_cache
from typing import Optional

from langchain_openai import ChatOpenAI

from app.config import settings


@lru_cache
def get_llm_client(
    model: Optional[str] = None,
    temperature: float = 0.7,
    streaming: bool = True,
) -> Optional[ChatOpenAI]:
    """Get a configured LLM client instance."""
    if not settings.OPENAI_API_KEY:
        return None

    return ChatOpenAI(
        model=model or settings.LLM_MODEL,
        temperature=temperature,
        streaming=streaming,
        api_key=settings.OPENAI_API_KEY,
    )


def get_embedding_model():
    """Get embedding model for semantic search."""
    if not settings.OPENAI_API_KEY:
        return None

    try:
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)
    except ImportError:
        return None
