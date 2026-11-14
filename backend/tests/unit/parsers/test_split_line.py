"""The shared row splitter and the header-driven call reader."""

from backend.services.parsers.common import raw_call, read_header, split_line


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
