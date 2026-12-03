"""Portable task semantics, separate from schema evidence and expected answers."""
from typing import Literal
from pydantic import BaseModel, Field


class RankingContract(BaseModel):
    n: int = Field(ge=1, le=10000)
    method: Literal['dense_rank', 'exact_rows']
    policy_origin: Literal['explicit', 'default_frequency_levels']


class RequestContract(BaseModel):
    ranking: RankingContract | None = None
    simultaneity: Literal['same_start', 'interval_overlap'] | None = None
    include_anchor: bool = True
    grouped_values_only: bool = False
    dose_values: bool = False
    notes: list[str] = Field(default_factory=list)
