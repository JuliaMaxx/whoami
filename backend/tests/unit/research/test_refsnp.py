"""Marker resolution from saved RefSNP records: values, cache, merges, failures."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from backend.services.research.refsnp import ResolveError, resolve

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "research"
API = "https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/"


def fixture(number: str) -> bytes:
    return (FIXTURES / f"refsnp-rs{number}.json").read_bytes()


def altered(number: str, edit: Callable[[dict[str, Any]], None]) -> bytes:
    """A saved record with one hand-made change, for cases RefSNP has no fixture of."""
    record = json.loads(fixture(number))
    edit(record)
    return json.dumps(record).encode("utf-8")


class FakeFetch:
    """Serves saved records by number (404 otherwise) and records every URL."""

    def __init__(self, replies: dict[str, tuple[int, bytes]] | None = None) -> None:
        self.replies = replies or {}
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        number = url.rsplit("/", 1)[-1]
        if number in self.replies:
            return self.replies[number]
        if (FIXTURES / f"refsnp-rs{number}.json").is_file():
            return 200, fixture(number)
        return 404, b'{"error":"Unknown RefSNP id"}'


def placements(marker: Any) -> list[tuple[str, str, int]]:
    return [(p.genome_build, p.chromosome, p.position) for p in marker.placements]


def test_rs671_is_the_aldh2_g_to_a_change(tmp_path: Path) -> None:
    fetch = FakeFetch()
    cache = tmp_path / "cache" / "refsnp"
    marker = resolve("rs671", cache_dir=cache, fetch=fetch)
    assert marker.rsid == "rs671" and marker.gene == "ALDH2"
    assert marker.reference_allele == "G" and marker.alleles == ["G", "A"]
    assert placements(marker) == [
        ("GRCh37", "12", 112241766),
        ("GRCh38", "12", 111803962),
    ]
    assert marker.url == "https://www.ncbi.nlm.nih.gov/snp/rs671"
    assert marker.warnings == []
    assert fetch.urls == [API + "671"]
    assert (cache / "rs671.json").read_bytes() == fixture("671"), "raw bytes cached"


def test_rs4988235_alternates_are_ordered_by_pooled_frequency(tmp_path: Path) -> None:
    marker = resolve("rs4988235", cache_dir=tmp_path, fetch=FakeFetch())
    assert marker.gene == "MCM6" and marker.reference_allele == "G"
    # A is the common alternate; T has one zero-count observation (known, 0),
    # C has no frequency at all (unknown, last).
    assert marker.alleles == ["G", "A", "T", "C"]
    assert placements(marker) == [
        ("GRCh37", "2", 136608646),
        ("GRCh38", "2", 135851076),
    ]
    assert len(marker.warnings) == 1
    assert "multi-allelic" in marker.warnings[0] and "G/A/T/C" in marker.warnings[0]


def test_rs182549_is_the_mcm6_c_to_t_change(tmp_path: Path) -> None:
    marker = resolve("rs182549", cache_dir=tmp_path, fetch=FakeFetch())
    assert marker.gene == "MCM6"
    assert marker.reference_allele == "C" and marker.alleles == ["C", "T"]
    assert placements(marker) == [
        ("GRCh37", "2", 136616754),
        ("GRCh38", "2", 135859184),
    ]
    assert marker.url == "https://www.ncbi.nlm.nih.gov/snp/rs182549"
    assert marker.warnings == []


def test_rsid_case_is_normalized(tmp_path: Path) -> None:
    marker = resolve(" RS671 ", cache_dir=tmp_path, fetch=FakeFetch())
    assert marker.rsid == "rs671" and (tmp_path / "rs671.json").is_file()
    with pytest.raises(ResolveError):
        resolve("671", cache_dir=tmp_path, fetch=FakeFetch())


def test_cached_record_is_used_without_fetching(tmp_path: Path) -> None:
    (tmp_path / "rs671.json").write_bytes(fixture("671"))

    def offline(url: str) -> tuple[int, bytes]:
        raise AssertionError(f"fetched {url} although the record is cached")

    marker = resolve("rs671", cache_dir=tmp_path, fetch=offline)
    assert marker.alleles == ["G", "A"] and marker.gene == "ALDH2"


def test_http_errors_and_malformed_bodies_raise_and_are_not_cached(
    tmp_path: Path,
) -> None:
    with pytest.raises(ResolveError, match="HTTP 404"):
        resolve("rs999999999", cache_dir=tmp_path, fetch=FakeFetch())
    with pytest.raises(ResolveError, match="not JSON"):
        resolve(
            "rs671",
            cache_dir=tmp_path,
            fetch=FakeFetch({"671": (200, b"<html>maintenance</html>")}),
        )
    with pytest.raises(ResolveError, match="not a JSON object"):
        resolve("rs671", cache_dir=tmp_path, fetch=FakeFetch({"671": (200, b"[]")}))
    with pytest.raises(ResolveError, match="HTTP 503"):
        resolve("rs671", cache_dir=tmp_path, fetch=FakeFetch({"671": (503, b"")}))
    assert list(tmp_path.iterdir()) == [], "nothing unusable is cached"


def test_merged_rsid_is_followed_once(tmp_path: Path) -> None:
    fetch = FakeFetch()  # rs2230021 was merged into rs671
    marker = resolve("rs2230021", cache_dir=tmp_path, fetch=fetch)
    assert marker.rsid == "rs2230021", "the requested id is kept"
    assert marker.alleles == ["G", "A"] and marker.gene == "ALDH2"
    assert placements(marker) == [
        ("GRCh37", "12", 112241766),
        ("GRCh38", "12", 111803962),
    ]
    assert marker.url == "https://www.ncbi.nlm.nih.gov/snp/rs671"
    assert marker.warnings == ["rs2230021 merged into rs671"]
    assert fetch.urls == [API + "2230021", API + "671"]
    assert (tmp_path / "rs2230021.json").is_file()
    assert (tmp_path / "rs671.json").is_file()


def test_merge_chains_and_empty_records_are_errors(tmp_path: Path) -> None:
    def merged(number: str, into: str) -> tuple[int, bytes]:
        record = {"refsnp_id": number, "merged_snapshot_data": {"merged_into": [into]}}
        return 200, json.dumps(record).encode("utf-8")

    chain = {
        "123": merged("123", "456"),
        "456": merged("456", "671"),
        "789": (200, b'{"refsnp_id":"789","citations":[]}'),
    }
    with pytest.raises(ResolveError, match="merged into rs456, which has no"):
        resolve("rs123", cache_dir=tmp_path, fetch=FakeFetch(chain))
    with pytest.raises(ResolveError, match="unusable record"):
        resolve("rs789", cache_dir=tmp_path, fetch=FakeFetch(chain))
    assert not (tmp_path / "rs789.json").exists()


def test_a_json_error_record_with_status_200_is_not_cached(tmp_path: Path) -> None:
    error = (200, b'{"error": {"code": 500, "message": "backend unavailable"}}')
    with pytest.raises(ResolveError, match="unusable record"):
        resolve("rs671", cache_dir=tmp_path, fetch=FakeFetch({"671": error}))
    assert list(tmp_path.iterdir()) == [], "the error record is not cached"
    marker = resolve("rs671", cache_dir=tmp_path, fetch=FakeFetch())
    assert marker.gene == "ALDH2", "the next run fetches the record again"


def test_markers_outside_the_autosomes_are_refused(tmp_path: Path) -> None:
    def on_chromosome_x(record: dict[str, Any]) -> None:
        for placement in record["primary_snapshot_data"]["placements_with_allele"]:
            placement["seq_id"] = placement["seq_id"].replace("NC_000012", "NC_000023")

    fetch = FakeFetch({"671": (200, altered("671", on_chromosome_x))})
    with pytest.raises(ResolveError, match="chromosome X.*only places autosomal"):
        resolve("rs671", cache_dir=tmp_path, fetch=fetch)


def without(seq_ids: tuple[str, ...]) -> Callable[[dict[str, Any]], None]:
    def edit(record: dict[str, Any]) -> None:
        snapshot = record["primary_snapshot_data"]
        snapshot["placements_with_allele"] = [
            p for p in snapshot["placements_with_allele"] if p["seq_id"] not in seq_ids
        ]

    return edit


def test_one_missing_build_warns_and_two_missing_builds_fail(tmp_path: Path) -> None:
    grch38_only = FakeFetch({"671": (200, altered("671", without(("NC_000012.11",))))})
    marker = resolve("rs671", cache_dir=tmp_path / "a", fetch=grch38_only)
    assert placements(marker) == [("GRCh38", "12", 111803962)]
    assert marker.warnings == ["rs671: no GRCh37 placement in the RefSNP record"]
    assert marker.alleles == ["G", "A"]

    neither = FakeFetch(
        {"671": (200, altered("671", without(("NC_000012.11", "NC_000012.12"))))}
    )
    with pytest.raises(ResolveError, match="no GRCh37 or GRCh38"):
        resolve("rs671", cache_dir=tmp_path / "b", fetch=neither)


def test_indel_alleles_are_ignored_with_a_warning(tmp_path: Path) -> None:
    def with_insertion(record: dict[str, Any]) -> None:
        for placement in record["primary_snapshot_data"]["placements_with_allele"]:
            if placement["seq_id"] == "NC_000012.12":
                spdi = dict(placement["alleles"][0]["allele"]["spdi"])
                spdi["inserted_sequence"] = "GA"
                placement["alleles"].append({"allele": {"spdi": spdi}, "hgvs": "x"})

    fetch = FakeFetch({"671": (200, altered("671", with_insertion))})
    marker = resolve("rs671", cache_dir=tmp_path, fetch=fetch)
    assert marker.alleles == ["G", "A"]
    assert marker.warnings == ["rs671: ignored non-SNV allele(s) G>GA"]


def test_unexpected_record_shapes_are_resolve_errors(tmp_path: Path) -> None:
    broken = {"671": (200, b'{"primary_snapshot_data":{"placements_with_allele":[1]}}')}
    with pytest.raises(ResolveError, match="unexpected RefSNP record"):
        resolve("rs671", cache_dir=tmp_path, fetch=FakeFetch(broken))


def test_alleles_that_differ_between_builds_warn(tmp_path: Path) -> None:
    def grch37_with_c(record: dict[str, Any]) -> None:
        for placement in record["primary_snapshot_data"]["placements_with_allele"]:
            if placement["seq_id"] == "NC_000012.11":
                spdi = dict(placement["alleles"][0]["allele"]["spdi"])
                spdi["inserted_sequence"] = "C"
                placement["alleles"].append({"allele": {"spdi": spdi}, "hgvs": "x"})

    fetch = FakeFetch({"671": (200, altered("671", grch37_with_c))})
    marker = resolve("rs671", cache_dir=tmp_path, fetch=fetch)
    assert marker.alleles == ["G", "A"], "the GRCh38 alleles are used"
    assert marker.warnings == [
        "rs671: the single-nucleotide alleles differ between builds (GRCh37 A/C/G, "
        "GRCh38 A/G); the GRCh38 alleles are used, check the GRCh37 orientation "
        "by hand"
    ]
