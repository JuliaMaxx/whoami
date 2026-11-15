"""What every DNA parser returns: the rows it read and the lines it could not."""

from pydantic import BaseModel, ConfigDict, Field


class AnalysisModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Variant(AnalysisModel):
    """One row of a DNA file.

    ``raw_genotype`` is the provider's literal call, which the ingest classifies;
    ``genotype`` is the parser's tolerant normalization of the same call;
    ``reference_allele`` is the file's REF base when the format states one (VCF)."""

    rsid: str = Field(min_length=1)
    chromosome: str = Field(min_length=1)
    position: int = Field(ge=1)
    genotype: list[str] | None
    raw_genotype: str | None = None
    reference_allele: str | None = None


class ParseResult(AnalysisModel):
    variants: list[Variant]
    errors: list[str]
