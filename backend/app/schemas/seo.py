from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.aeo import CriterionEvidence


SEORuleId = Literal[
    "seo.title_present",
    "seo.meta_description_present",
    "seo.h1_present",
    "seo.images_alt",
    "seo.content_length",
]


class SEORuleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: SEORuleId
    passed: bool
    evidence: list[CriterionEvidence] = Field(default_factory=list)
