"""Deterministic inputs for the research pipeline tests: one marker, one paper."""

import json
from typing import Any

from backend.models.trait import Finding, Placement, Provenance, Source
from backend.services.research.llm import LLMClient, LLMConfig, LLMUnavailable
from backend.services.research.types import (
    Document,
    DraftContent,
    DraftMeaning,
    DraftOutcome,
    DraftRule,
    DraftSection,
    Effect,
    ResolvedMarker,
    Results,
    Seed,
)


def seed() -> Seed:
    return Seed(
        trait_id="alcohol_flush",
        name="Alcohol Flush Reaction",
        category="health",
        synonyms=["alcohol flushing"],
        keywords=["alcohol", "ALDH2"],
        rsids=["rs671"],
        pmids=["2562960"],
        effect=effect(),
    )


def results(
    no_copies: str = "No flush", one_copy: str = "Flushes", two_copies: str = "Flushes"
) -> Results:
    """The curator's result per genotype; the default reads as dominant."""
    return Results.model_validate(
        {
            "no_copies": {"label": no_copies},
            "one_copy": {"label": one_copy},
            "two_copies": {"label": two_copies},
        }
    )


def effect() -> Effect:
    return Effect(rsid="rs671", allele="A", results=results(), pmid="2562960")


def resolved() -> dict[str, ResolvedMarker]:
    return {
        "rs671": ResolvedMarker(
            rsid="rs671",
            gene="ALDH2",
            reference_allele="G",
            alleles=["G", "A"],
            placements=[
                Placement(genome_build="GRCh37", chromosome="12", position=112241766),
                Placement(genome_build="GRCh38", chromosome="12", position=111803962),
            ],
            url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/671",
        )
    }


def sources() -> list[Source]:
    return [
        Source(
            id="dbsnp_rs671",
            name="dbSNP rs671",
            url="https://www.ncbi.nlm.nih.gov/snp/rs671",
            reference="NCBI dbSNP, RefSNP rs671",
            notes="Placements and alleles of the marker.",
        ),
        Source(
            id="pmid_2562960",
            name="Crabb et al. 1989",
            url="https://pubmed.ncbi.nlm.nih.gov/2562960/",
            reference="Journal of Clinical Investigation 83(1):314-316",
            notes="Dominant inactive ALDH2 allele.",
            doi="10.1172/JCI113875",
            pmid="2562960",
        ),
    ]


def findings() -> list[Finding]:
    return [
        Finding(
            id="f1",
            source_id="pmid_2562960",
            statement="The inactive ALDH2 allele behaves dominantly for enzyme "
            "deficiency and alcohol sensitivity.",
            locator="Abstract",
            support="supports",
            rsid="rs671",
            allele="A",
            phenotype="alcohol flushing",
            quote="the inactive ALDH2 allele is dominant",
        ),
        Finding(
            id="f2",
            source_id="dbsnp_rs671",
            statement="rs671 is a G to A change in ALDH2.",
            locator="RefSNP record",
            support="context",
            rsid="rs671",
        ),
    ]


def documents() -> list[Document]:
    return [
        Document(
            id="pmid-2562960",
            pmid="2562960",
            title="Genotypes for aldehyde dehydrogenase deficiency",
            abstract="We found that the inactive ALDH2 allele is dominant in "
            "liver samples from Japanese subjects.",
            url="https://pubmed.ncbi.nlm.nih.gov/2562960/",
            origin="seed",
        )
    ]


def section(title: str) -> DraftSection:
    return DraftSection(
        title=title,
        body="In the included research the reduced-function allele was linked "
        "to flushing after alcohol, with one copy enough to show an effect.",
        finding_ids=["f1"],
    )


def outcome(key: str, tone: str, label: str, copies: str) -> DraftOutcome:
    return DraftOutcome(
        key=key,
        tone=tone,  # type: ignore[arg-type]
        label=label,
        headline=f"You carry {copies} of the ALDH2 allele linked to flushing.",
        headline_tooltip=f"With {copies} of the reduced-function allele, flushing "
        "was reported more often in the included research.",
        card_tooltip=f"For alcohol flush reaction, your file shows {copies} of the "
        "allele linked to flushing in the included research.",
        outcome_summary=f"In the included studies, {copies} of the A allele went "
        "with more frequent flushing after drinking alcohol.",
        finding_ids=["f1"],
    )


def content() -> DraftContent:
    return DraftContent(
        description="Flushing after alcohol, linked to one ALDH2 marker in the "
        "included research.",
        simple_summary="One ALDH2 marker is linked to flushing after alcohol.",
        technical_summary="rs671 in ALDH2 changes acetaldehyde breakdown; the A "
        "allele behaves dominantly for enzyme deficiency in the included research.",
        model_limit_summary="One marker, one phenotype; severity is not predicted.",
        simple=[section("What happens")],
        genetic=[section("The marker")],
        technical=[section("The enzyme")],
        practical_takeaway=[section("What to do with it")],
        research_spotlight=[section("The study")],
        evidence_level="strong",
        evidence_rationale="A replicated, dominant, single-marker effect.",
        keywords=["flushing"],
        marker_summaries={"rs671": "ALDH2 variant affecting acetaldehyde breakdown."},
        marker_finding_ids={"rs671": ["f1", "f2"]},
        genotype_meanings=[
            DraftMeaning(
                rsid="rs671",
                genotype="GG",
                meaning="No copy of the reduced-function allele.",
                effect="Lower flushing likelihood",
                outcome="no_copies",
            ),
            DraftMeaning(
                rsid="rs671",
                genotype="AG",
                meaning="One copy of the reduced-function allele.",
                effect="Higher flushing likelihood",
                outcome="one_copy",
            ),
            DraftMeaning(
                rsid="rs671",
                genotype="AA",
                meaning="Two copies of the reduced-function allele.",
                effect="Higher flushing likelihood",
                outcome="two_copies",
            ),
        ],
        strategy="decision_table",
        primary_marker="rs671",
        rules=[
            DraftRule(genotype="GG", outcome="no_copies"),
            DraftRule(genotype="AG", outcome="one_copy"),
            DraftRule(genotype="AA", outcome="two_copies"),
        ],
        outcomes=[
            outcome("no_copies", "less_likely", "Less likely", "no copy"),
            outcome("one_copy", "likely", "Likely", "one copy"),
            outcome("two_copies", "likely", "Likely", "two copies"),
        ],
        limitations=["Severity is not predicted."],
    )


def provenance() -> Provenance:
    return Provenance(method="pipeline", run_id="test-run", generator="test")


class FakeTransport:
    """Scripted HTTP answers for the LLM client; records every request."""

    def __init__(
        self,
        replies: list[tuple[int, Any]],
        models_status: int | None = 200,
        models: tuple[str, ...] = ("fake-model", "m", "llama3.1:8b"),
    ):
        self.replies = list(replies)
        self.models_status = models_status
        self.models = models
        self.requests: list[dict[str, Any]] = []

    def __call__(
        self, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        if body is None:
            if self.models_status is None:
                raise LLMUnavailable("connection refused")
            listed = {"data": [{"id": model} for model in self.models]}
            return self.models_status, json.dumps(listed).encode("utf-8")
        self.requests.append(json.loads(body))
        status, reply = self.replies.pop(0)
        if isinstance(reply, (dict, list)):
            text = json.dumps(reply)
        else:
            text = str(reply)
        completion = {
            "message": {"role": "assistant", "content": text},
            "done": True,
            "done_reason": "stop",
        }
        return status, json.dumps(completion).encode("utf-8")


def client(transport: FakeTransport) -> LLMClient:
    return LLMClient(
        LLMConfig(base_url="http://fake/v1", model="fake-model"), transport=transport
    )
