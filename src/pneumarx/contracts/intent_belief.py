"""Auditable interpretation hypotheses; weights are not calibrated probabilities."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class IntentEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: Literal['question', 'history', 'schema', 'dictionary']
    quote: str = Field(min_length=1)


class IntentHypothesis(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(min_length=1)
    reading: str = Field(min_length=1)
    weight: float = Field(ge=0, le=1)
    evidence: list[IntentEvidence] = Field(min_length=1)


class IntentBeliefState(BaseModel):
    model_config = ConfigDict(extra='forbid')
    raw_request: str
    prior: list[IntentHypothesis] = Field(min_length=1, max_length=3)
    posterior: list[IntentHypothesis] = Field(min_length=1, max_length=3)
    selected_id: str | None = None
    selection_reason: str
    unresolved_questions: list[str] = Field(default_factory=list)
    calibration: Literal['uncalibrated_relative_weight'] = 'uncalibrated_relative_weight'

    @model_validator(mode='after')
    def consistent(self):
        for distribution in [self.prior, self.posterior]:
            if len({h.id for h in distribution}) != len(distribution):
                raise ValueError('Hypothesis IDs must be unique')
            if abs(sum(h.weight for h in distribution) - 1) > .001:
                raise ValueError('Relative weights must sum to one')
        if {h.id for h in self.prior} != {h.id for h in self.posterior}:
            raise ValueError('Evidence updates preserve candidate identities')
        if self.selected_id is not None and self.selected_id not in {h.id for h in self.posterior}:
            raise ValueError('Selection must name a posterior hypothesis')
        return self
