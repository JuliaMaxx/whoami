"""Malformed or out-of-scope rows never become a clean genotype.

Each case was once read as a usable call: a malformed VCF duplicate, a
multi-sample VCF whose header is space-separated or missing, a two-letter
AncestryDNA allele1, a tab row with an empty or shifted column."""

import json
from itertools import product
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.dna_format_detector import detect_format
from backend.services.ingest import call_status, observe, read_upload
from backend.services.parsers.common import normalize_chromosome

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "backend/tests/dna_samples"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
VCF_ROW = "12\t112241766\trs671\tG\tA\t50\tPASS\tDP=40\tGT:DP:GQ\t0/1:40:99"
ANCESTRY_ROW = "rs671\t12\t112241766\tA\tG"


@pytest.fixture
def rs671() -> Marker:
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    marker = entry.marker("rs671")
    assert marker is not None
    return marker


def lines_of(name: str) -> list[str]:
    return (SAMPLES / name).read_text(encoding="utf-8").split("\n")


def vcf_with_extra(row: str) -> list[str]:
    lines = lines_of("vcf/vcf_traits.vcf")
    lines.insert(lines.index(VCF_ROW) + 1, row)
    return lines


@pytest.mark.parametrize(
    "duplicate",
    [
        "12\t11224176x\trs671\tG\tA\t50\tPASS\t.\tGT\t1/1",
        "chrUn_gl000220\t112241766\trs671\tG\tA\t50\tPASS\t.\tGT\t1/1",
        "12\t112241766\trs671\tG\tA",
    ],
)
def test_vcf_malformed_duplicate_withholds_the_clean_row(
    rs671: Marker, duplicate: str
) -> None:
    upload = read_upload(vcf_with_extra(duplicate))
    assert "rs671" in upload.invalid_rsids
    assert observe(upload, rs671).status == "unsupported"
    assert upload.lines_skipped == 1


@pytest.mark.parametrize("ids", ["rs671;rs999", "rs999;rs671"])
def test_vcf_semicolon_ids_name_every_rsid(rs671: Marker, ids: str) -> None:
    lines = lines_of("vcf/vcf_traits.vcf")
    lines[lines.index(VCF_ROW)] = VCF_ROW.replace("\trs671\t", f"\t{ids}\t")
    upload = read_upload(lines)
    assert observe(upload, rs671).status == "found"
    assert "rs999" in upload.rows and not upload.invalid_rsids


def test_vcf_reference_outside_the_studied_pair_is_withheld(rs671: Marker) -> None:
    lines = lines_of("vcf/vcf_traits.vcf")
    lines[lines.index(VCF_ROW)] = VCF_ROW.replace("\tG\tA\t", "\tC\tA\t")
    seen = observe(read_upload(lines), rs671)
    assert seen.status == "unsupported" and "reference allele C" in seen.note


def test_vcf_gatk_reference_name_declares_the_build() -> None:
    lines = lines_of("vcf/vcf_traits.vcf")
    reference = next(line for line in lines if line.startswith("##reference"))
    lines[lines.index(reference)] = "##reference=file:///Homo_sapiens_assembly19.fasta"
    assert read_upload(lines).genome_build == "GRCh37"


@pytest.mark.parametrize(
    "header",
    [
        "#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT S1 S2",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2",
        None,
    ],
)
def test_multi_sample_vcf_is_refused_however_it_is_laid_out(header: str | None) -> None:
    lines = [
        "##fileformat=VCFv4.2",
        *([header] if header else []),
        "12\t112241766\trs671\tG\tA\t50\tPASS\t.\tGT\t0/1\t1/1",
    ]
    with pytest.raises(ValueError, match="multi-sample"):
        read_upload(lines)


def test_single_sample_header_with_a_trailing_tab_is_accepted() -> None:
    lines = [
        "##fileformat=VCFv4.2",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\t",
        "12\t112241766\trs671\tG\tA\t50\tPASS\t.\tGT\t0/1",
    ]
    assert read_upload(lines).provider == "vcf"


def test_vcf_sample_with_dropped_trailing_fields_reads_gt(rs671: Marker) -> None:
    lines = lines_of("vcf/vcf_traits.vcf")
    lines[lines.index(VCF_ROW)] = VCF_ROW.replace("0/1:40:99", "0/1")
    found = observe(read_upload(lines), rs671)
    assert found.status == "found" and found.genotype == "AG"


@pytest.mark.parametrize(
    "row",
    [
        "rs671\t12\t112241766\tAG\t",  # allele2 empty
        "rs671\t12\t112241766\tAG",  # allele2 missing
        "rs671\t12\t112241766\tA\tGG",  # allele2 two letters
    ],
)
def test_ancestry_malformed_split_alleles_are_withheld(rs671: Marker, row: str) -> None:
    lines = lines_of("ancestry/ancestry_traits.txt")
    lines[lines.index(ANCESTRY_ROW)] = row
    assert observe(read_upload(lines), rs671).status != "found"


@pytest.mark.parametrize(
    "row",
    [
        "rs671\t\t12\t112241766\tAG",  # empty column before the chromosome
        "rs671\t12\t\t112241766\tAG",  # empty column before the position
    ],
)
def test_tab_row_with_a_shifted_column_is_withheld(rs671: Marker, row: str) -> None:
    lines = lines_of("23andme/23andme_traits.txt")
    original = next(line for line in lines if line.startswith("rs671\t"))
    lines[lines.index(original)] = row
    assert observe(read_upload(lines), rs671).status == "unsupported"


def test_a_comment_mentioning_ancestry_does_not_name_the_provider() -> None:
    lines = [
        "# Living DNA customer genotype data download file",
        "# Your ancestry results are on the website",
        "rs671\t12\t112241766\tAG",
        "rs4988235\t2\t136608646\tAG",
        "rs182549\t2\t136616754\tCT",
    ]
    assert detect_format(lines) == "livingdna"


def test_ancestry_chromosome_codes() -> None:
    assert [normalize_chromosome(code) for code in ("23", "24", "25", "26")] == [
        "X",
        "Y",
        "XY",
        "MT",
    ]


@pytest.mark.parametrize("first,second", list(product("ACGT", repeat=2)))
def test_allele_order_never_changes_the_observation(
    rs671: Marker, first: str, second: str
) -> None:
    def seen(call: str) -> tuple[str, str | None]:
        lines = lines_of("23andme/23andme_traits.txt")
        original = next(line for line in lines if line.startswith("rs671\t"))
        lines[lines.index(original)] = f"rs671\t12\t112241766\t{call}"
        observation = observe(read_upload(lines), rs671)
        return observation.status, observation.genotype

    assert seen(first + second) == seen(second + first)
    assert call_status(first + second) == "found"
