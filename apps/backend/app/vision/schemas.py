from pydantic import BaseModel, Field, model_validator


class Candidate(BaseModel, extra="forbid", strict=True):
    food: str = Field(min_length=1, max_length=120)
    low_g: int = Field(gt=0, le=10000)
    high_g: int = Field(gt=0, le=10000)

    @model_validator(mode="after")
    def validate_range(self):
        if self.low_g > self.high_g:
            raise ValueError("Invalid portion range")
        return self


class Suggestions(BaseModel, extra="forbid", strict=True):
    items: list[Candidate] = Field(max_length=20)
    uncertainties: list[str] = Field(max_length=20)


class Recognition(BaseModel):
    suggestions: Suggestions
    model_version: str | None = None
