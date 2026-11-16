"""Is a phenotype the trait itself? Shared by the plan, the model findings and
the checks.

A phenotype names the trait when the trait name or one of its synonyms occurs
in it as a phrase (words compared in order, after dropping generic words such
as "reaction" or "of") and both have the same polarity. One shared word is not
enough: "alcohol consumption" is not "alcohol flush reaction". "Lactose
intolerance" is the opposite of "lactose digestion ability", so it never names
that trait.

Words of speed or amount ("slow", "rapid", "high", "reduced") give a phenotype
a direction the trait name may not have: "slow caffeine metabolism" is not
"caffeine processing speed". A phenotype names the trait only when every such
word also occurs in the term it matched, so a direction is never guessed; a
curator declares it with a seed's ``phenotype_terms`` ("rapid metabolizer").
Plural endings are folded ("metabolizers" is "metabolizer")."""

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
# Words that give a phenotype a direction of speed or amount.
DIRECTION_WORDS = frozenset(
    "slow slower fast faster rapid ultrarapid poor extensive intermediate high "
    "higher low lower increased increase decreased decrease reduced reduction "
    "elevated enhanced diminished greater lesser more less accelerated delayed "
    "prolonged efficient inefficient weak weaker strong stronger normal ultra "
    "quick quicker shorter longer".split()
)
# A direction word right before or after a trait phrase in a quote gives it a
# direction ("slow caffeine metabolism", "caffeine metabolism was slower");
# one further away describes something else ("low enzyme activity and
# alcohol flushing"). Linking verbs are skipped.
DIRECTION_REACH = 1
LINKING_WORDS = frozenset("was were is are be been being became remained".split())


def _fold(word: str) -> str:
    """A plural folded to its singular: "metabolizers" -> "metabolizer";
    "status", "analysis" and "class" stay as they are."""
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def phrase_words(text: str) -> list[str]:
    """The words of a phrase that carry meaning, in order, plurals folded."""
    folded = (_fold(word) for word in WORD.findall(text.casefold()))
    return [word for word in folded if word not in GENERIC_WORDS]


def direction_words(text: str) -> set[str]:
    """The words of speed or amount in a phrase."""
    return set(phrase_words(text)) & DIRECTION_WORDS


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
    or a synonym of that same polarity occurs in it as a phrase that carries
    every direction word of the phenotype ("slow caffeine metabolism" does not
    name "caffeine metabolism")."""
    if not phenotype:
        return False
    negative = is_negative(phenotype)
    if negative != is_negative(name):
        return False
    directions = direction_words(phenotype)
    return any(
        is_negative(term) == negative
        and contains_phrase(phenotype, term)
        and directions <= direction_words(term)
        for term in (name, *synonyms)
    )


def about_trait(phenotype: str | None, name: str, synonyms: Iterable[str]) -> bool:
    """The phenotype is about the trait, in either polarity or direction: the
    name or a synonym occurs in it as a phrase. Whether a finding counts as
    evidence for or against the trait at all, not which allele it counts."""
    if not phenotype:
        return False
    return any(contains_phrase(phenotype, term) for term in (name, *synonyms))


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


def undeclared_direction(quote: str, name: str, synonyms: Iterable[str]) -> set[str]:
    """Direction words the quote puts next to a trait phrase that the phrase
    itself does not carry: "slow" in "C allele carriers showed slow caffeine
    metabolism" when the term is "caffeine metabolism". A model that leaves
    "slow" out of its phenotype must not turn the finding into the trait's own
    direction. A word that a trait phrase in the quote carries is declared
    ("increased" when "increased caffeine metabolism" is a term and occurs)."""
    words = [word for word in phrase_words(quote) if word not in LINKING_WORDS]
    terms = [term for term in (name, *synonyms) if contains_phrase(quote, term)]
    declared = set().union(*(direction_words(term) for term in terms))
    found: set[str] = set()
    for term in terms:
        needle = phrase_words(term)
        size = len(needle)
        for start in range(len(words) - size + 1):
            if words[start : start + size] != needle:
                continue
            near = words[max(0, start - DIRECTION_REACH) : start]
            near += words[start + size : start + size + DIRECTION_REACH]
            found |= (set(near) & DIRECTION_WORDS) - declared
    return found
