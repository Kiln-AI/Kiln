import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List

from litellm import Usage
from pydantic import BaseModel, Field

from kiln_ai.datamodel.embedding import EmbeddingConfig

logger = logging.getLogger(__name__)


class Embedding(BaseModel):
    vector: list[float] = Field(description="The vector of the embedding.")


class EmbeddingResult(BaseModel):
    embeddings: list[Embedding] = Field(description="The embeddings of the text.")

    usage: Usage | None = Field(default=None, description="The usage of the embedding.")


@dataclass
class EmbeddingByteBudget:
    remaining: int

    def reserve(self, texts: list[str]) -> None:
        amount = sum(len(text.encode()) for text in texts)
        if amount > self.remaining:
            raise ValueError(
                "This embedding batch exceeds the remaining checked index budget."
            )
        self.remaining -= amount


class BaseEmbeddingAdapter(ABC):
    """
    Base class for all embedding adapters.

    Should be subclassed by each embedding adapter.
    """

    def __init__(self, embedding_config: EmbeddingConfig):
        self.embedding_config = embedding_config
        self.byte_budget: EmbeddingByteBudget | None = None

    async def generate_embeddings(self, input_texts: List[str]) -> EmbeddingResult:
        if not input_texts:
            return EmbeddingResult(
                embeddings=[],
                usage=None,
            )

        if self.byte_budget is not None:
            self.byte_budget.reserve(input_texts)
        return await self._generate_embeddings(input_texts)

    @abstractmethod
    async def _generate_embeddings(self, input_texts: List[str]) -> EmbeddingResult:
        pass
