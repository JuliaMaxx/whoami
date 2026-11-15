"""Is a phenotype the trait itself? Shared by the plan, the model findings and
the checks.

A phenotype names the trait when the trait name or one of its synonyms occurs
in it as a phrase (words compared in order, after dropping generic words such
as "reaction" or "of") and both have the same polarity. One shared word is not
enough: "alcohol consumption" is not "alcohol flush reaction". "Lactose
intolerance" is the opposite of "lactose digestion ability", so it never names
that trait."""

import re
from collections.abc import Iterable

WORD = re.compile(r"[a-z0-9]+")
# Words that name no phenotype of their own ("alcohol flush reaction" and
# "allergic reaction" are not the same trait).
GENERIC_WORDS = frozenset(
    "the and with for from of to in on by ability reaction response trait traits "
    "type adult level levels related associated measurement phenotype".split()
)
# Words that turn a phenotype into its absence or opposite.
NEGATIVE_WORDS = frozenset(
    "intolerance intolerant deficiency deficient non nonpersistence hypolactasia "
    "malabsorption maldigestion inability unable insensitivity insensitive "
    "nontaster nontasters absence absent loss lack lacking impaired impairment "
    "resistance resistant".split()
)


def phrase_words(text: str) -> list[str]:
    """The words of a phrase that carry meaning, in order."""
    return [word for word in WORD.findall(text.casefold()) if word not in GENERIC_WORDS]


def is_negative(text: str) -> bool:
    """The phrase names an absence or the opposite of a phenotype."""
    return bool(set(phrase_words(text)) & NEGATIVE_WORDS)


def contains_phrase(text: str, phrase: str) -> bool:
    """The phrase's words occur in the text consecutively and in order."""
    needle, haystack = phrase_words(phrase), phrase_words(text)
    size = len(needle)
    if not size:
        return False
    return any(
        haystack[start : start + size] == needle
        for start in range(len(haystack) - size + 1)
    )


def names_trait(phenotype: str | None, name: str, synonyms: Iterable[str]) -> bool:
    """The phenotype is the trait: same polarity as the trait name, and the name
    or a synonym of that same polarity occurs in it as a phrase."""
    if not phenotype:
        return False
    negative = is_negative(phenotype)
    if negative != is_negative(name):
        return False
    return any(
        is_negative(term) == negative and contains_phrase(phenotype, term)
        for term in (name, *synonyms)
    )


def quote_states_phenotype(
    quote: str, phenotype: str, name: str, synonyms: Iterable[str]
) -> bool:
    """The quote names the phenotype, or (when the phenotype is the trait) the
    trait name or a synonym of the same polarity."""
    if contains_phrase(quote, phenotype):
        return True
    terms = [name, *synonyms]
    if not names_trait(phenotype, name, terms):
        return False
    negative = is_negative(phenotype)
    return any(
        is_negative(term) == negative and contains_phrase(quote, term) for term in terms
    )
