"""Frozen source identities and authorized indexing work for a checked library."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from kiln_ai.datamodel.extraction import Extraction


MAX_CHECKED_INDEX_BYTES = 20_000_000


class CheckedExtraction(BaseModel):
    extraction_id: str = Field(min_length=1)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    allow_chunking: bool
    allow_embedding: bool

    async def read(self, extraction: Extraction) -> str:
        if extraction.id != self.extraction_id:
            raise ValueError("The checked extraction has changed.")
        text = await extraction.output_content()
        if (
            text is None
            or hashlib.sha256(text.encode()).hexdigest() != self.text_sha256
        ):
            raise ValueError("The checked extraction text has changed.")
        return text


class CheckedIndexInputs(BaseModel):
    max_embedding_bytes: int = Field(
        default=MAX_CHECKED_INDEX_BYTES, ge=0, le=MAX_CHECKED_INDEX_BYTES
    )
    documents: dict[str, CheckedExtraction] = Field(min_length=1)
