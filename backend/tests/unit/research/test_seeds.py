from backend.services.research.seeds import find_seed, load_seeds, seed_for, slug


def test_seed_file_lists_the_five_traits_with_markers() -> None:
    seeds = load_seeds()
    assert [seed.trait_id for seed in seeds] == [
        "alcohol_flush",
        "lactose_intolerance",
        "caffeine_metabolism",
        "eye_color",
        "bitter_taste",
    ]
    assert all(seed.rsids and seed.pmids for seed in seeds)


def test_names_and_synonyms_find_a_seed() -> None:
    seeds = load_seeds()
    assert find_seed("Lactose digestion ability", seeds) is not None
    assert find_seed("lactase persistence", seeds).trait_id == "lactose_intolerance"  # type: ignore[union-attr]
    assert find_seed("ALCOHOL  flushing", seeds).trait_id == "alcohol_flush"  # type: ignore[union-attr]
    assert find_seed("Hair curl", seeds) is None


def test_unknown_trait_gets_a_bare_seed_and_a_warning() -> None:
    seed, warnings = seed_for("Hair curl", load_seeds())
    assert seed.trait_id == "hair_curl" and seed.rsids == []
    assert warnings and "No seed" in warnings[0]
    assert slug("  Eye  Colour! ") == "eye_colour"
