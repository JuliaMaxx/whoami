"""Model drafter: the model writes the friendly text, the code everything else.

Contract used by ``run.py``::

    prompt_version(prompts_dir) -> str
    draft_entry(seed, resolved, alleles, sources, findings, *, llm,
                prompts_dir, provenance, snippet_ids, notes, tally, rated,
                background)
        -> TraitEntry

- The prompt (``curation/prompts/``) gives the facts: trait, gene, marker
  and alleles, each result with its genotype and the curator's label (and
  headline, if any), the effect's paper, the snippets ranked by
  ``sentences.snippets``, what the genes do (NCBI Gene) and the trait's
  everyday Wikipedia text (``background.py``). No finding ids, no word counts.
- The model answers with a ``DraftProse`` object: the description, the two
  summaries, a list of sections per layer, a summary per marker and, per
  result, the headline tooltip, the outcome summary and the headline (only
  when the curator left it blank). Each layer has as many sections as the
  hand-written alcohol entry, or one more (``SECTION_COUNTS``, 17 to 22 in
  all), each about two to four sentences; Ollama holds the reply to these
  counts through the schema.
- The code writes the rest: labels, tones, card tooltips, the deciding
  marker's genotype meanings (from the final headlines), evidence, keywords,
  limitations, the model limit summary and every citation. Sections cite the
  snippets' findings; results cite the curator's declaration, then the GWAS
  hit.
- ``clean`` checks every model text sentence by sentence and drops a
  sentence that breaks a rule: a number (none in result texts, headlines and
  summaries; in a section only numbers a snippet states), medical advice, a
  repeat of a sentence from an earlier slot (the same words, or mostly the
  same content words in another order), the wrong direction (another
  result's label in a result text, or "intermediate" under a dominant or
  recessive reading). A sentence that opens by pointing back ("This change",
  "It", ``POINTING``) right after a dropped one is dropped too, since it
  would point at nothing; it counts as ``dropped_dangling``, not as a rule
  the model broke. A text past its length is cut at the last whole
  sentence. A summary or result text left empty gets the template's text for
  that field only; a section left empty, or cut below ``MIN_SECTION_KEPT``
  characters, is left out.
- A layer that ends below its fewest sections (sections left out, or a
  server that ignored the counts) is asked for the missing ones in one call
  (``rewrite_sections``): the same prompt with a short request added at its
  end, so Ollama reads only the new lines. A new section stands only if it
  passes the same checks. A layer with no section at all gets the template's
  section. Without research sentences the research layer needs only one.
- A model headline is kept when it is a sentence of four words or more with
  no digits that names its label (by stem, the words together, with no
  negation before them: ``names_label_stem``); else
  "Your result: <label>.". A curator's headline always wins.
- Headlines that fell back are asked for once more in one short call
  (``reask_headlines``): the chosen model's fallbacks passed one slot in ten,
  nearly all bare-label headlines.
- ``tally`` counts the slots kept and fallen back, the sentences dropped by
  rule (``dropped_length`` counts texts cut short, not sentences), the
  sentences dropped only because the one before was (``dropped_dangling``,
  the pipeline's gap, listed apart in the warning line), the sections left
  out, the rewrite and the re-ask. A reply that is
  not JSON (``LLMError``) or keeps no slot (``DraftError``) makes ``run.py``
  use the template drafter."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from backend.models.trait import Allele, Finding, Provenance, Source, TraitEntry

from .assemble import assemble_entry
from .checks import (
    DECLARED_LOCATOR,
    direction_problem,
    quantity_problem,
    strip_identifiers,
    unsupported_numbers,
)
from .llm import LLMClient, LLMError
from .sentences import split_sentences
from .templates import (
    COPIES,
    GWAS_LOCATOR,
    OUTCOME_KEYS,
    Plan,
    Rating,
    build_meanings,
    draft_content,
    plan_entry,
)
from .types import Background, DraftContent, DraftSection, ResolvedMarker, Seed

SYSTEM_PROMPT = "draft-entry.system.md"
USER_PROMPT = "draft-entry.user.md"
SCHEMA = "draft-entry.schema.json"
DRAFT_MAX_TOKENS = 6000  # a draft of 17-22 sections is about 2,500-3,500 tokens
REWRITE_TOKENS_PER_SECTION = 400
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")
TEXTS = ("description", "simple_summary", "technical_summary")
# Sections per layer (fewest, most): the hand-written alcohol entry's counts.
SECTION_COUNTS = {
    "simple": (3, 4),
    "genetic": (4, 5),
    "technical": (3, 4),
    "practical_takeaway": (3, 4),
    "research_spotlight": (4, 5),
}
GROUPS = tuple(SECTION_COUNTS)
# A section body in the schema: at least about two sentences. No maximum in
# the schema (a long repetition slows a grammar); the cleaner cuts at 900.
MIN_SECTION_CHARS = 180
MIN_SECTION_KEPT = 60  # a section cut shorter by the checks is left out
UNTITLED = "More about it"  # the title of a section whose own title broke a rule
COPIES_OF = {key: copies for copies, key in OUTCOME_KEYS.items()}
# The longest text each kind of slot keeps, in characters.
MAX_CHARS = {
    "summary": 320,
    "section": 900,
    "title": 80,
    "result": 400,
    "headline": 120,
}
ADVICE = re.compile(
    r"\b(?:doses?|dosage|mg|medications?|medicines?|prescri\w*|consult\w*|"
    r"doctors?|treatments?)\b|\bshould (?:drink|eat|avoid)\b"
    # Telling the reader to take more or less (seen with qwen2.5:7b).
    r"|\b(?:limit|reduce|cut (?:back|down)(?: on)?) (?:your |their )?"
    r"(?:intake|consumption|caffeine|coffee|alcohol|dairy|milk)\b"
    r"|\bdrink (?:less|more)\b|\b(?:want|need) to avoid\b|\benjoy more\b",
    re.IGNORECASE,
)
IN_BETWEEN = re.compile(r"\b(?:intermediate|in[ -]between|medium)\b", re.IGNORECASE)
# A sentence that opens by pointing back ("This change ...", "It ..."): kept
# only when the sentence before it was kept too. A pointing word later in the
# sentence ("... because of this change") is not caught, and an "It" or
# "That" that points at nothing ("It is thought that ...") is dropped too.
POINTING = re.compile(r"[\"'“‘(\[]?(?:This|These|That|Those|It|Its|They|Their|Such)\b")
NOT_A_WORD = re.compile(r"[^\w\s]")
REASK_SYSTEM = (
    "You write short headlines for whoami, a genetics explainer for curious "
    "people. Each headline is one sentence to the reader, uses the result's "
    "word, has no numbers and gives no advice. Return one JSON object."
)
REASK_MAX_TOKENS = 200
NEGATIONS = frozenset(
    "no not never non without don't doesn't didn't cannot can't isn't".split()
)
MIN_REPEAT_WORDS = 5
MIN_HEADLINE_WORDS = 4
# Two sentences repeat each other when this share of their content words is
# the same ("The A allele makes the enzyme less active" and "The enzyme is
# less active with the A allele"); each needs at least MIN_CONTENT_WORDS.
SAME_CONTENT = 0.6
MIN_CONTENT_WORDS = 6
SMALL_WORDS = frozenset(
    "a an the and or but of to in on at by for with from as is are was were be "
    "been it its this that these those your you their they them which can may "
    "so than then there what when who how".split()
)
# Why a section was left out, as the rewrite request says it.
REASONS = {
    "repeat": "it repeated an earlier point",
    "numbers": "it used numbers the research sentences do not give",
    "advice": "it gave advice",
    "empty": "it was empty",
    "short": "too little of it was left after the checks",
}
REWRITE_REQUEST = (
    "## Rewrite\n\nSome sections were left out or missing. Write new ones in "
    "the same voice and under the same rules, each on a point that none of "
    "the sections already written makes."
)


class DraftError(RuntimeError):
    """The model contributed no usable draft, or a prompt file is unusable."""


def prompt_version(prompts_dir: Path) -> str:
    """A short content hash of every prompt file, so drafts record what asked."""
    digest = hashlib.sha256()
    for path in sorted(prompts_dir.glob("*")) if prompts_dir.is_dir() else []:
        if path.is_file():
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    *,
    llm: LLMClient,
    prompts_dir: Path,
    provenance: Provenance,
    snippet_ids: list[str] | None = None,
    notes: list[str] | None = None,
    tally: dict[str, int] | None = None,
    rated: Rating | None = None,
    background: Background | None = None,
) -> TraitEntry:
    """The template's draft with the model's checked texts laid over it."""
    plan = plan_entry(seed, resolved, alleles, findings)
    by_id = {finding.id: finding for finding in findings}
    snippets = [by_id[i] for i in snippet_ids or [] if i in by_id]
    schema = prose_schema(
        compact_schema(_read(prompts_dir / SCHEMA)), plan, resolved, bool(snippets)
    )
    user = render_user_prompt(
        _read(prompts_dir / USER_PROMPT),
        seed,
        resolved,
        alleles,
        sources,
        findings,
        snippets,
        schema=json.dumps(schema, separators=(",", ":")),
        background=background,
    )
    system = _read(prompts_dir / SYSTEM_PROMPT)
    reply = llm.complete_json(
        system,
        user,
        max_tokens=DRAFT_MAX_TOKENS,
        schema=schema,
        store=False,  # cached only once it yields a draft
    )
    reply.pop("_meta", None)
    base = draft_content(seed, resolved, alleles, sources, findings, plan, rated=rated)
    counts: dict[str, int] = {}
    cleaner = Cleaner(plan, snippets, counts, seed.name, sources)
    content, sections = laid_over(reply, base, plan, findings, snippets, cleaner)
    if not counts.get("slots_model"):
        raise DraftError("the model's reply has no usable text for any slot")
    llm.accept()  # the reply gave usable text: cache it before asking again
    sections = rewrite_sections(sections, system, user, schema, llm, cleaner, base)
    content = with_sections(content, sections, base, cleaner)
    content = reask_headlines(content, plan, seed, llm, cleaner)
    content = content.model_copy(
        update={
            "genotype_meanings": build_meanings(
                seed, resolved, alleles, plan, content.outcomes
            )
        }
    )
    entry = assemble_entry(
        seed, resolved, alleles, sources, findings, content, provenance
    )
    if notes is not None:
        notes.append(tally_note(counts))
        notes.extend(cleaner.failures)
    if tally is not None:
        tally.update(counts)
    return entry


PIPELINE_DROPS = frozenset({"dropped_dangling"})  # gaps the checks made


def tally_note(counts: dict[str, int]) -> str:
    """ "model text kept in 21 of 22 slots; 1 fell back to the template;
    sentences dropped: numbers 1, repeat 3; pipeline gaps: dangling 2". The
    sentences dropped are the model's rule breaks; a sentence dropped only
    because the one before it was (``PIPELINE_DROPS``) is the pipeline's gap
    and is listed apart, so it is never counted against the model."""
    kept, fell = counts.get("slots_model", 0), counts.get("slots_template", 0)

    def listed(names: list[str]) -> str:
        return ", ".join(
            f"{name.removeprefix('dropped_')} {counts[name]}" for name in names
        )

    drops = sorted(n for n, c in counts.items() if n.startswith("dropped_") and c)
    rules = listed([n for n in drops if n not in PIPELINE_DROPS])
    note = (
        f"model text kept in {kept} of {kept + fell} slots; {fell} fell back to "
        f"the template; sentences dropped: {rules or 'none'}"
    )
    gaps = listed([n for n in drops if n in PIPELINE_DROPS])
    if gaps:
        note += f"; pipeline gaps: {gaps}"
    if counts.get("sections_left_out"):
        note += f"; sections left out: {counts['sections_left_out']}"
    if counts.get("rewrite_calls"):
        asked = counts.get("rewrite_kept", 0) + counts.get("rewrite_failed", 0)
        note += f"; rewrite kept {counts.get('rewrite_kept', 0)} of {asked} sections"
    return note


# -- the schema ---------------------------------------------------------------


def compact_schema(text: str) -> dict[str, Any]:
    """The draft schema without its "title" and "description" texts (the
    models' docstrings, written for programmers). A property named
    "description" is an object and stays."""
    try:
        schema = json.loads(text)
    except json.JSONDecodeError as error:
        raise DraftError(f"the draft schema is not JSON: {error}") from error

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: strip(item)
                for key, item in value.items()
                if not (key in ("title", "description") and isinstance(item, str))
            }
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    stripped = strip(schema)
    if not isinstance(stripped, dict):
        raise DraftError("the draft schema is not a JSON object")
    return stripped


def prose_schema(
    schema: dict[str, Any],
    plan: Plan,
    resolved: dict[str, ResolvedMarker],
    has_snippets: bool = True,
) -> dict[str, Any]:
    """The schema with this plan's outcome keys and the markers' rsIDs as
    named, required properties (a grammar built from the schema, Ollama's,
    enforces only the properties it can see), each layer's number of
    sections and each section's least length. A result whose headline the
    curator wrote is not asked for one. Without research sentences the
    research layer needs one section, so the model is not pushed to invent
    studies."""
    schema = json.loads(json.dumps(schema))  # a copy
    properties = schema.setdefault("properties", {})
    section = schema.get("$defs", {}).get("SectionProse", {})
    body = section.get("properties", {}).get("body")
    if body is not None:
        body["minLength"] = MIN_SECTION_CHARS
    for group, (fewest, most) in SECTION_COUNTS.items():
        if group == "research_spotlight" and not has_snippets:
            fewest = 1
        properties[group] = {
            "type": "array",
            "items": {"$ref": "#/$defs/SectionProse"},
            "minItems": fewest,
            "maxItems": most,
        }
    outcome = schema.get("$defs", {}).get("OutcomeProse", {})
    keyed: dict[str, Any] = {}
    for key in outcome_keys(plan):
        item = json.loads(json.dumps(outcome))
        copies = COPIES_OF.get(key)
        # No headline is asked when the curator wrote one, nor for an
        # educational entry (its headline is the code's).
        fixed = copies is None or plan.result(copies).headline is not None
        if fixed:
            item.get("properties", {}).pop("headline", None)
        item["required"] = [
            name
            for name in ("headline", "headline_tooltip", "outcome_summary")
            if name in item.get("properties", {})
        ]
        keyed[key] = item
    properties["outcomes"] = _named(keyed)
    properties["marker_summaries"] = _named(
        {rsid: {"type": "string", "minLength": 1} for rsid in resolved}
    )
    return schema


def _named(items: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": items,
        "required": list(items),
        "additionalProperties": False,
    }


def outcome_keys(plan: Plan) -> list[str]:
    if plan.strategy == "educational":
        return ["educational"]
    return [OUTCOME_KEYS[copies] for copies in (0, 1, 2)]


# -- the prompt ---------------------------------------------------------------


def render_user_prompt(
    template: str,
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    snippets: list[Finding],
    *,
    schema: str,
    background: Background | None = None,
) -> str:
    """Fill the ``{{placeholders}}`` of the user template with the facts."""
    plan = plan_entry(seed, resolved, alleles, findings)
    background = background or Background()
    by_source = {source.id: source for source in sources}
    declared = next((f for f in findings if f.locator == DECLARED_LOCATOR), None)
    paper = by_source.get(declared.source_id) if declared else None
    fields = {
        "trait_name": seed.name,
        "facts": "\n".join(_fact_lines(seed, resolved, alleles, plan)),
        "results": "\n".join(_result_lines(plan, alleles)),
        "paper": (
            f"{paper.name}: {paper.notes.split(' Linked automatically')[0]}"
            if paper
            else "None given."
        ),
        "snippets": "\n".join(
            f"{number}. {finding.quote or finding.statement} "
            f"({_source_name(finding, by_source)})"
            for number, finding in enumerate(snippets, 1)
        )
        or "None found.",
        "genes": "\n".join(
            f"- {symbol}: {summary}" for symbol, summary in background.genes.items()
        )
        or "None found.",
        "everyday": background.everyday or "None found.",
        "sections": "\n".join(_section_lines(schema)),
        "schema": schema.strip(),
    }
    unknown = [key for key in PLACEHOLDER.findall(template) if key not in fields]
    if unknown:
        raise DraftError(
            f"the user prompt template has unknown placeholders: {unknown}"
        )
    # One pass, so a "{{...}}" inside a paper or Wikipedia text is left alone.
    return PLACEHOLDER.sub(lambda match: fields[match.group(1)], template)


def _section_lines(schema: str) -> list[str]:
    """ "- simple: 3 or 4 sections", one line per layer, from the schema."""
    properties = json.loads(schema or "{}").get("properties", {})
    lines = []
    for group in GROUPS:
        layer = properties.get(group, {})
        if "minItems" in layer:
            lines.append(
                f"- {group}: {layer['minItems']} or {layer['maxItems']} sections"
            )
    return lines


def _source_name(finding: Finding, by_source: dict[str, Source]) -> str:
    source = by_source.get(finding.source_id)
    return source.name if source else finding.source_id


def _fact_lines(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    plan: Plan,
) -> list[str]:
    marker = resolved[plan.primary]
    first, second = alleles[plan.primary]
    lines = [
        f"- Trait: {seed.name}"
        + (f" (also called {', '.join(seed.synonyms)})" if seed.synonyms else ""),
        f"- Gene: {marker.gene or 'none (an intergenic region)'}",
        f"- Marker: {plan.primary}, alleles {first} and {second}",
    ]
    if plan.strategy == "decision_table":
        counted = plan.effect[plan.primary]
        lines.append(f"- The result counts copies of the {counted} allele")
    others = [rsid for rsid in resolved if rsid != plan.primary]
    if others:
        lines.append(f"- Other markers, shown for context only: {', '.join(others)}")
    return lines


def _result_lines(plan: Plan, alleles: dict[str, list[Allele]]) -> list[str]:
    """ "- one_copy, AC (one copy of A): Slow, the same result as CC" """
    if plan.strategy == "educational":
        return [
            "- No genotype is turned into a result: this entry explains the "
            'marker. Write the single outcome "educational" and give no '
            "genotype a direction (faster, higher, more)."
        ]
    genotypes = plan.genotypes(plan.primary, alleles)
    allele = plan.effect[plan.primary]
    labels = [plan.result(copies).label.casefold() for copies in (0, 1, 2)]
    lines = []
    for copies in (0, 1, 2):
        result = plan.result(copies)
        line = (
            f"- {OUTCOME_KEYS[copies]}, {genotypes[copies]} ({COPIES[copies]} of "
            f"{allele}): {result.label}"
        )
        shared = [genotypes[other] for other in (0, 2) if labels[other] == labels[1]]
        if copies == 1 and shared:
            line += f", the same result as {shared[0]}"
        if result.headline:
            line += f'; headline fixed: "{result.headline}"'
        else:
            line += (
                "; its headline is a short sentence to the reader with the word "
                f'"{result.label.lower()}"'
            )
        lines.append(line)
    return lines


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise DraftError(f"prompt file {path.name} cannot be read: {error}") from error


# -- checking the reply ------------------------------------------------------


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _words(sentence: str) -> list[str]:
    return NOT_A_WORD.sub(" ", sentence.casefold()).split()


def _masked(text: str, label: str, labels: list[str]) -> str:
    """The text in lower case with every longer label that holds this one
    blanked out ("non-taster" when the label is "Taster")."""
    plain, wanted = text.casefold(), label.casefold()
    for other in labels:
        longer = other.casefold()
        if longer != wanted and wanted in longer:
            plain = plain.replace(longer, " ")
    return plain


def names_label(text: str, label: str, labels: list[str]) -> bool:
    """The text names the label as the start of a word ("slow" in "slowly",
    not in "breakfast"), not inside a longer label ("Taster" in
    "non-taster")."""
    plain = _masked(text, label, labels)
    return re.search(rf"(?<!\w){re.escape(label.casefold())}", plain) is not None


def headline_problem(
    headline: str, label: str, others: list[str] | tuple[str, ...] = ()
) -> str | None:
    """Why a model headline cannot stand, or None: it is a sentence of four
    words or more, has no digits and names its label (``names_label_stem``:
    "slowly" for "Slow", "flushing" for "Flushes")."""
    if any(char.isdigit() for char in strip_identifiers(headline)):
        return "it has a number"
    if len(headline.split()) < MIN_HEADLINE_WORDS:
        return "it is not a sentence"  # "slow" alone says no more than the label
    if not names_label_stem(headline, label, list(others)):
        return f'it does not say "{label}"'
    return None


def names_label_stem(text: str, label: str, labels: list[str]) -> bool:
    """Like ``names_label``, with the label's words matched by their stems,
    together and in order ("flushing" for "Flushes", "digest lactose" for
    "Digests lactose"; a synonym such as "quickly" for "Fast" does not count).
    A negation word of the label must be whole ("no" is not "not"). A
    negation just before it ("do not flush") reverses it, so it does not
    count, unless the label itself is negative ("No flush")."""
    plain = _masked(text, label, labels)
    words = re.findall(r"\w+", label.casefold())
    parts = []
    for word in words:
        if word in NEGATIONS:
            parts.append(rf"{re.escape(word)}\b")  # "no" is not "not" or "now"
            continue
        stem = re.sub(r"(?:es|s|ing|ed)$", "", word) if len(word) > 4 else word
        parts.append(rf"{re.escape(stem)}\w*")
    negative = bool(words) and words[0] in NEGATIONS
    for match in re.finditer(rf"(?<!\w){r'\W+'.join(parts)}", plain):
        before = re.findall(r"[\w']+", plain[: match.start()])[-3:]
        if negative or not any(word in NEGATIONS for word in before):
            return True
    return False


class Cleaner:
    """Checks the model's texts sentence by sentence, in the order of the page,
    and counts what it keeps, drops and replaces."""

    def __init__(
        self,
        plan: Plan,
        snippets: list[Finding],
        counts: dict[str, int],
        trait_name: str,
        sources: list[Source] | None = None,
    ) -> None:
        self.plan = plan
        # A section may use a number its snippets state, as the checks read
        # them: the sentence and its paper's citation ("Cornelis et al. 2006").
        by_source = {source.id: source for source in sources or []}
        backing = []
        for finding in snippets:
            backing += [finding.quote or finding.statement, finding.locator]
            source = by_source.get(finding.source_id)
            if source is not None:
                backing += [source.name, source.reference]
        self.backing = " ".join(backing)
        self.snippet_ids = [finding.id for finding in snippets]  # sections cite them
        self.counts = counts
        self.trait_name = trait_name
        self.earlier: list[list[str]] = []  # the kept sentences' words so far
        self.fallen_headlines: set[str] = set()  # outcome keys asked again
        # Sections left out: (layer, title, why), for the rewrite request.
        self.left_out: list[tuple[str, str, str]] = []
        # Why a rewrite or re-ask call failed, with the server's finish
        # reason ("length": cut off by its allowance), for run.json.
        self.failures: list[str] = []
        self.last_rule = ""  # the last rule a sentence broke in ``kept``
        self.labels = (
            [plan.result(copies).label for copies in (0, 1, 2)]
            if plan.strategy == "decision_table"
            else []
        )

    def count(self, name: str) -> None:
        self.counts[name] = self.counts.get(name, 0) + 1

    def repeats(self, words: list[str]) -> bool:
        content = {word for word in words if word not in SMALL_WORDS}
        for other in self.earlier:
            short, long = sorted((words, other), key=len)
            if len(short) >= MIN_REPEAT_WORDS and (
                f" {' '.join(short)} " in f" {' '.join(long)} "  # whole words
            ):
                return True
            # The same point in other order: most content words shared.
            theirs = {word for word in other if word not in SMALL_WORDS}
            if (
                min(len(content), len(theirs)) >= MIN_CONTENT_WORDS
                and len(content & theirs) / len(content | theirs) >= SAME_CONTENT
            ):
                return True
        return False

    def problem_in_title(self, title: str) -> bool:
        """A section title with a number or advice is not kept."""
        return bool(quantity_problem(title) or ADVICE.search(title))

    def problem(self, sentence: str, kind: str, label: str | None) -> str | None:
        """The rule a sentence breaks, or None."""
        if kind == "section":
            if unsupported_numbers(sentence, self.backing):
                return "numbers"
        elif quantity_problem(sentence):
            return "numbers"
        if ADVICE.search(sentence):
            return "advice"
        if self.repeats(_words(sentence)):
            return "repeat"
        if label is not None:
            others = [x for x in self.labels if x.casefold() != label.casefold()]
            named = [x for x in others if names_label(sentence, x, self.labels)]
            if named and not names_label(sentence, label, self.labels):
                return "direction"
            # Under a dominant or recessive reading one copy is never "in
            # between"; a result's own label ("Medium") does not count.
            own = re.sub(re.escape(label), " ", sentence, flags=re.IGNORECASE)
            if self.plan.inheritance != "unclear" and IN_BETWEEN.search(own):
                return "direction"
        if (
            kind == "marker"
            and self.plan.strategy == "educational"
            and direction_problem(sentence, [self.trait_name])
        ):
            return "direction"
        return None

    def clean(
        self,
        text: str,
        kind: str,
        fallback: str,
        label: str | None = None,
    ) -> str:
        """The text with every rule-breaking sentence dropped and cut to its
        length; the fallback when nothing is left (an empty text included)."""
        kept = self.kept(text, kind, label)
        if not kept:
            self.count("slots_template")
            return fallback
        self.count("slots_model")
        return kept

    def kept(self, text: str, kind: str, label: str | None = None) -> str:
        """The sentences of ``text`` that break no rule, up to its length;
        "" when none does. Kept sentences count as on the page from now on."""
        limit = MAX_CHARS["summary" if kind in ("marker", "summary") else kind]
        kept: list[str] = []
        self.last_rule = "empty"
        after_drop = False  # the sentence before this one was dropped
        for sentence in split_sentences(text) if text else []:
            rule = self.problem(sentence, kind, label)
            if rule:  # a rule the model broke counts first, dangling or not
                self.count(f"dropped_{rule}")
                self.last_rule = rule
                after_drop = True
                continue
            if after_drop and POINTING.match(sentence):
                # "This change ..." after its subject was dropped points at
                # nothing; the pipeline made the gap, so it is not counted as
                # the model's rule break, and ``last_rule`` keeps the cause.
                self.count("dropped_dangling")
                continue
            after_drop = False
            if len(" ".join([*kept, sentence])) > limit:
                self.count("dropped_length")
                break
            kept.append(sentence)
        self.earlier.extend(_words(sentence) for sentence in kept)
        return " ".join(kept)

    def sections(
        self, group: str, items: list[Any], cited: list[str]
    ) -> list[DraftSection]:
        """The model's sections of one layer that keep enough text, each
        citing the snippets; a section left empty or cut below
        ``MIN_SECTION_KEPT`` characters is left out and noted in
        ``left_out``."""
        kept = []
        for item in items[: SECTION_COUNTS[group][1]]:
            item = item if isinstance(item, dict) else {}
            title = _text(item.get("title"))
            if len(title) > MAX_CHARS["title"]:  # cut at a whole word
                title = title[: MAX_CHARS["title"]].rsplit(" ", 1)[0]
            if not title or self.problem_in_title(title):
                title = UNTITLED
            mark = len(self.earlier)
            body = self.kept(_text(item.get("body")), "section")
            if len(body) >= MIN_SECTION_KEPT:
                self.count("slots_model")
                kept.append(DraftSection(title=title, body=body, finding_ids=cited))
                continue
            if body:  # a short rest: its words are not on the page after all
                self.last_rule = "short"
                del self.earlier[mark:]
            self.count("sections_left_out")
            self.left_out.append((group, title, self.last_rule))
        return kept


def laid_over(
    reply: dict[str, Any],
    base: DraftContent,
    plan: Plan,
    findings: list[Finding],
    snippets: list[Finding],
    cleaner: Cleaner,
) -> tuple[DraftContent, dict[str, list[DraftSection]]]:
    """``base`` (the template's content) with every model text that survives
    the checks laid over it, slot by slot in the order of the result page:
    the reader's own result first, so a sentence repeated later is dropped
    from the trait's texts, not from the result. The sections are returned
    apart, per layer (a layer may be short or empty here), for
    ``rewrite_sections`` and ``with_sections``."""
    update: dict[str, Any] = {
        "outcomes": _outcomes(reply, base, plan, findings, cleaner)
    }
    for name in TEXTS:
        update[name] = cleaner.clean(
            _text(reply.get(name)), "summary", getattr(base, name)
        )
    sections = {}
    for group in GROUPS:
        items = reply.get(group)
        sections[group] = cleaner.sections(
            group,
            items if isinstance(items, list) else [],
            _cited(group, base, cleaner),
        )
    written = reply.get("marker_summaries")
    written = written if isinstance(written, dict) else {}
    update["marker_summaries"] = {
        rsid: cleaner.clean(_text(written.get(rsid)), "marker", text)
        for rsid, text in base.marker_summaries.items()
    }
    return base.model_copy(update=update), sections


def rewrite_sections(
    sections: dict[str, list[DraftSection]],
    system: str,
    user: str,
    schema: dict[str, Any],
    llm: LLMClient,
    cleaner: Cleaner,
    base: DraftContent,
) -> dict[str, list[DraftSection]]:
    """One more call for the layers below their fewest sections (the
    schema's ``minItems``): the first prompt again (Ollama keeps it read)
    with a request at its end that names what those layers lost and why and
    the titles already written. A new section passes the same checks as the
    first ones; one that fails counts in ``rewrite_failed`` only."""
    counts = cleaner.counts
    fewest = {group: schema["properties"][group]["minItems"] for group in sections}
    needed = {
        group: fewest[group] - len(kept)
        for group, kept in sections.items()
        if len(kept) < fewest[group]
    }
    if not needed:
        return sections
    titles = [section.title for kept in sections.values() for section in kept]
    request = [
        REWRITE_REQUEST,
        "",
        *(
            f'- Left out from {group}: "{title}", because {REASONS.get(why, why)}.'
            for group, title, why in cleaner.left_out
            if group in needed
        ),
        f"- The sections already written have these titles: "
        f"{'; '.join(titles) or 'none'}.",
        "- Write exactly: "
        + ", ".join(f"{count} for {group}" for group, count in needed.items())
        + ".",
    ]
    reply_schema = {
        "$defs": schema.get("$defs", {}),
        **_named(
            {
                group: {
                    "type": "array",
                    "items": {"$ref": "#/$defs/SectionProse"},
                    "minItems": count,
                    "maxItems": count,
                }
                for group, count in needed.items()
            }
        ),
    }
    counts["rewrite_calls"] = counts.get("rewrite_calls", 0) + 1
    try:
        reply = llm.complete_json(
            system,
            user + "\n\n" + "\n".join(request),
            max_tokens=REWRITE_TOKENS_PER_SECTION * sum(needed.values()),
            schema=reply_schema,
        )
    except LLMError as error:
        cleaner.failures.append(f"the rewrite call failed: {error}")
        counts["rewrite_failed"] = counts.get("rewrite_failed", 0) + sum(
            needed.values()
        )
        return sections
    result = dict(sections)
    for group, count in needed.items():
        items = reply.get(group)
        items = items[:count] if isinstance(items, list) else []
        left_out = counts.pop("sections_left_out", 0)
        new = cleaner.sections(group, items, _cited(group, base, cleaner))
        counts.pop("sections_left_out", None)  # a failed rewrite is not one more
        if left_out:
            counts["sections_left_out"] = left_out
        counts["rewrite_kept"] = counts.get("rewrite_kept", 0) + len(new)
        counts["rewrite_failed"] = counts.get("rewrite_failed", 0) + count - len(new)
        result[group] = [*sections[group], *new]
    return result


def _cited(group: str, base: DraftContent, cleaner: Cleaner) -> list[str]:
    """What a model section cites: the snippets, else the template's section."""
    return cleaner.snippet_ids or getattr(base, group)[0].finding_ids


def with_sections(
    content: DraftContent,
    sections: dict[str, list[DraftSection]],
    base: DraftContent,
    cleaner: Cleaner,
) -> DraftContent:
    """``content`` with the model's sections; a layer left with none keeps
    the template's section. A title used twice in one layer gets " (2)", so
    every section of a layer has its own title."""
    update: dict[str, list[DraftSection]] = {}
    for group in GROUPS:
        if sections[group]:
            seen: dict[str, int] = {}
            update[group] = []
            for section in sections[group]:
                seen[section.title] = seen.get(section.title, 0) + 1
                if seen[section.title] > 1:
                    title = f"{section.title} ({seen[section.title]})"
                    section = section.model_copy(update={"title": title})
                update[group].append(section)
        else:
            cleaner.count("slots_template")
            update[group] = getattr(base, group)
    return content.model_copy(update=update)


def _outcomes(
    reply: dict[str, Any],
    base: DraftContent,
    plan: Plan,
    findings: list[Finding],
    cleaner: Cleaner,
) -> list[Any]:
    """Each result's texts, checked against each other and later against the
    page's texts, but not against another result's: a reader sees only their
    own result, and two genotypes with the same result may say the same."""
    written = reply.get("outcomes")
    written = written if isinstance(written, dict) else {}
    support = _result_citations(plan, findings)
    outcomes = []
    before, seen = list(cleaner.earlier), []
    for outcome in base.outcomes:
        cleaner.earlier = list(before)
        mine = written.get(outcome.key)
        mine = mine if isinstance(mine, dict) else {}
        copies = COPIES_OF.get(outcome.key)
        label = plan.result(copies).label if copies is not None else None
        changes: dict[str, Any] = {}

        def clean(field: str, kind: str, text: str | None = None) -> str:
            written = _text(mine.get(field)) if text is None else text
            return cleaner.clean(written, kind, getattr(outcome, field), label)

        fixed = plan.result(copies).headline if copies is not None else None
        if fixed:  # the curator's headline is on the page: never repeat it
            cleaner.earlier.append(_words(fixed))
        elif copies is not None:
            built = outcome.headline  # "Your result: <label>."
            mark = len(cleaner.earlier)
            fell = cleaner.counts.get("slots_template", 0)
            headline = clean("headline", "headline")
            if cleaner.counts.get("slots_template", 0) > fell:
                cleaner.fallen_headlines.add(outcome.key)  # every sentence dropped
            # Checked after cleaning: what remains must still name its result.
            elif headline != built and headline_problem(
                headline, label or "", cleaner.labels
            ):
                cleaner.count("dropped_label")
                cleaner.count("slots_template")
                cleaner.counts["slots_model"] -= 1
                cleaner.fallen_headlines.add(outcome.key)
                del cleaner.earlier[mark:]  # its words are not on the page
                headline = built
            changes["headline"] = headline
        changes["headline_tooltip"] = clean("headline_tooltip", "result")
        changes["outcome_summary"] = clean("outcome_summary", "result")
        if support and copies is not None:
            changes["finding_ids"] = support
        outcomes.append(outcome.model_copy(update=changes))
        seen.extend(cleaner.earlier[len(before) :])
    cleaner.earlier = [*before, *seen]  # the page's texts repeat no result
    return outcomes


def reask_headlines(
    content: DraftContent,
    plan: Plan,
    seed: Seed,
    llm: LLMClient,
    cleaner: Cleaner,
) -> DraftContent:
    """One short second call for the headlines that fell back to "Your
    result: <label>." (most often the model wrote the bare label). The
    measured fallback rate of qwen2.5:7b, 10 of 91 slots, nine of them
    headlines, is past the plan's one in ten. The call sends only the trait
    and the labels, so it costs seconds, not a second read of the prompt; a
    headline it returns stands only when it passes the same sentence rules
    and the headline check."""
    counts = cleaner.counts
    failed = {
        key: plan.result(COPIES_OF[key]).label
        for key in sorted(cleaner.fallen_headlines)
    }
    if not failed:
        return content
    user = "\n".join(
        [
            f"Trait: {seed.name}.",
            "Write one headline per result: one short sentence to the reader "
            "that uses the result's word, like \"You are probably an early "
            'riser." for the result "Early riser".',
            *(f'- {key}: "{label}"' for key, label in failed.items()),
        ]
    )
    schema = _named({key: {"type": "string", "minLength": 1} for key in failed})
    counts["reask_calls"] = counts.get("reask_calls", 0) + 1
    try:
        reply = llm.complete_json(
            REASK_SYSTEM, user, max_tokens=REASK_MAX_TOKENS, schema=schema
        )
    except LLMError as error:
        cleaner.failures.append(f"the headline re-ask failed: {error}")
        counts["reask_failed"] = counts.get("reask_failed", 0) + 1
        return content  # the built headlines stay
    outcomes = []
    for outcome in content.outcomes:
        text = _text(reply.get(outcome.key)) if outcome.key in failed else ""
        label = failed.get(outcome.key, "")
        if (
            text
            and len(text) <= MAX_CHARS["headline"]
            and len(split_sentences(text)) == 1
            and cleaner.problem(text, "headline", label) is None
            and not headline_problem(text, label, cleaner.labels)
        ):
            outcome = outcome.model_copy(update={"headline": text})
            counts["slots_template"] -= 1
            counts["slots_model"] += 1
            counts["reask_kept"] = counts.get("reask_kept", 0) + 1
        outcomes.append(outcome)
    return content.model_copy(update={"outcomes": outcomes})


def _result_citations(plan: Plan, findings: list[Finding]) -> list[str]:
    """The curator's declaration first, then the first GWAS hit of the
    deciding marker for the trait."""
    declared = [f.id for f in findings if f.locator == DECLARED_LOCATOR]
    hits = [
        f.id
        for f in findings
        if f.rsid == plan.primary
        and f.support == "supports"
        and f.locator.startswith(GWAS_LOCATOR)
    ]
    return [*declared[:1], *hits[:1]]
