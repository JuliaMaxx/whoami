"""The shared row splitter and the header-driven call reader."""

from backend.services.ingest import call_status
from backend.services.parsers.common import (
    literal_call,
    raw_call,
    read_header,
    split_fields,
    split_line,
)


def test_quoted_csv_fields_lose_their_quotes_but_keep_commas_inside() -> None:
    assert split_line('"rs4988235","2","136608646","AA"') == [
        "rs4988235",
        "2",
        "136608646",
        "AA",
    ]
    assert split_line('"rs1","1","100","A,G"') == ["rs1", "1", "100", "A,G"]


def test_plain_delimiters_still_work() -> None:
    assert split_line("rs1\t1\t100\tAG") == ["rs1", "1", "100", "AG"]
    assert split_line("rs1  1 100 AG\r") == ["rs1", "1", "100", "AG"]
    assert split_line("rs123\t1,1000 AA") == ["rs123", "1", "1000", "AA"]
    assert split_line("rs1,1,100,") == ["rs1", "1", "100"], "empty field dropped"
    assert split_line("") == []


def test_header_row_maps_columns_and_raw_call_follows_it() -> None:
    header = read_header(split_line("RSID,Chromosome,Position,Result,Quality"))
    assert header == {
        "rsid": 0,
        "chromosome": 1,
        "position": 2,
        "result": 3,
        "quality": 4,
    }
    assert raw_call(["rs1", "1", "100", "AG", "99"], header) == "AG"
    split = read_header(split_line("rsid,chromosome,position,allele1,allele2"))
    assert raw_call(["rs1", "1", "100", "A", "G"], split) == "AG"
    assert raw_call(["rs1", "1", "100", "0", "0"], split) == "00"
    assert raw_call(["rs1", "1", "100"], split) is None
    assert read_header(["rs1", "1", "100", "AG"]) is None
    assert read_header(["# rsid", "chromosome"]) == {"rsid": 0, "chromosome": 1}


def test_raw_call_without_header_guesses_split_alleles_only_for_allele_fields() -> None:
    assert raw_call(["rs1", "1", "100", "A", "G"], None) == "AG"
    assert raw_call(["rs1", "1", "100", "--", "--"], None) == "----"
    assert raw_call(["rs1", "1", "100", "AG", "extra"], None) == "AG"
    assert raw_call(["rs1", "1", "100", "AG"], None) == "AG"
    assert raw_call(["rs1", "1", "100"], None) is None


def test_split_fields_keeps_a_junk_call_whole() -> None:
    assert split_fields("rs1\t1\t100\tAA Z") == ["rs1", "1", "100", "AA Z"]
    assert split_fields('"rs1","1","100","AA Z"') == ["rs1", "1", "100", "AA Z"]
    assert split_fields("rs1,1,100,") == ["rs1", "1", "100", ""]
    assert split_fields("rs1 1 100 AA") == ["rs1", "1", "100", "AA"]


def test_literal_call_never_cleans_a_malformed_field() -> None:
    line = "rs1\t1\t100\tAA Z"
    assert literal_call(line, None, split_line(line)) == "AA Z"
    header = read_header(split_line("rsid\tchromosome\tposition\tgenotype\textra"))
    line = "rs1\t1\t100\tA/A\tnote with spaces"
    assert literal_call(line, header, split_line(line)) == "A/A"
    split = read_header(split_line("rsid,chromosome,position,allele1,allele2"))
    line = "rs1,1,100,0,0"
    assert literal_call(line, split, split_line(line)) == "00"
    line = "rs1,1,100,"
    assert literal_call(line, None, split_line(line)) == ""
    # A tab row whose fields do not line up with the columns is unusable text.
    line = "rs123\t1,1000 AA"
    assert call_status(literal_call(line, None, split_line(line))) == "unsupported"
    line = "rs123\t1,1000,A,A"
    assert call_status(literal_call(line, None, split_line(line))) == "unsupported"


def test_literal_call_withholds_tab_rows_that_do_not_line_up() -> None:
    line = "rs123\t 1 1000\tA\tA"
    assert call_status(literal_call(line, None, split_line(line))) == "unsupported"
    line = "rs123 1 1000 AA"
    assert literal_call(line, None, split_line(line)) == "AA"
