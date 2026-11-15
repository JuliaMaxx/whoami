# Thesis experiment: curating a trait by hand versus with the pipeline

This is the protocol for the measured comparison between the two catalogs.
The tooling under `backend/services/experiment` only measures. Every entry,
manual or pipeline, is written, reviewed and approved by you; the numbers in
the report come from files you fill in and from what the pipeline leaves on
disk.

## Before anything is measured: pre-register

Decide the new traits and the order before running the pipeline or writing a
line of a manual entry for them, and write that decision here:

| Trait id | Name | First method | Decided on |
| --- | --- | --- | --- |
| | | | |

Two or three new traits, chosen for what the thesis needs (a classic
single-gene trait, a trait with weaker evidence), never for what the pipeline
handles well. Alternate the first method: trait one manual first, trait two
pipeline first, trait three manual first. The second method for a trait starts
only after the first is approved, and the first version stays untouched while
the second is written.

The five original traits are curated both ways too, but you know them well, so
their times are reported separately from the pre-registered traits.

## Keep the pipeline fixed

Use one model, one prompt version and one seed file for every measured run.
The run record (`curation/runs/<run_id>/run.json`) stores the model, the prompt
version and the timing; if any of them has to change mid-way, say so in the
thesis and treat the runs before and after as different conditions.

## Record active minutes as you go: `curation/effort.csv`

One row per sitting, written at the end of the sitting, not from memory the
next day. Columns:

- `trait_id`, the entry id, for example `lactose_intolerance`.
- `method`, `manual` or `pipeline`.
- `phase`, one of `research` (finding and reading sources), `drafting`
  (writing the entry by hand; for the pipeline, preparing the seed, running the
  command and dealing with a failed run), `review` (checking every slot and
  fact against the sources and editing) and `approval` (the final read-through
  and the approve step).
- `active_minutes`, time actually spent on that trait in that phase. Stop the
  clock for anything else. The pipeline's own run time is not active time; the
  run record keeps it and the report shows it next to your minutes.
- `date`, as `YYYY-MM-DD`.
- `run_id`, pipeline rows only: the run folder name, such as
  `lactose_intolerance-20261120T093000Z`.
- `notes`, anything a reader of the numbers should know ("second run after a
  timeout", "re-read the Crabb paper").

Several rows for the same trait, method and phase are summed.

## Keep the first pass

The pipeline keeps its own: `curation/runs/<run_id>/draft.json` is the
untouched first pass and must never be edited; `curation/drafts/<trait_id>.json`
is the working copy you review and approve. For a manual entry, copy the first
complete draft to `curation/first-pass/manual/<trait_id>.json` before the
review phase starts, so the same diff can be made for your own edits.

## Rate readability blind: `curation/readability.csv`

After both versions of a trait are approved, rate the texts slot by slot
without knowing which method wrote them. A workable way: for each slot, put
the two texts in a sheet in an order decided by a coin flip recorded on a
separate page, rate both, then look up the coin flips and fill the `method`
column. Columns:

- `trait_id` and `method` as above.
- `slot`, the path of the text as the diff command prints it, for example
  `texts.simple_summary`, `texts.layers.simple[Why it matters].body` or
  `outcomes[one_copy].headline`. A paragraph is named by its block and its
  title, not its position; a title used twice in one block gets ` (2)` after
  it. Outcome keys are the entry's own, so the two methods of a trait may name
  the same outcome differently. Rate the same set of slots for both methods
  of a trait; the summary slots, the first paragraph of each layer, the
  headlines and the outcome summaries are a reasonable set. A row whose slot
  is not a text of the approved entry of that trait and method (a typo, a
  position instead of a title, a paragraph renamed after rating) is listed
  under "Problems" and left out of the mean.
- `score_1_to_5`, where 1 is hard to follow and 5 is clear at first reading.
- `rated_blind`, `yes` only when you could not tell which version was which at
  the moment of rating; otherwise `no`, and the report shows it.
- `rater` and `date`.

## The two commands

Both run from the project root with the project's Python.

`python -m backend.services.experiment diff <first-pass.json> <approved.json>`
compares two versions of one entry slot by slot. It prints the counts of text
slots and facts that were changed, added, removed and unchanged, the finding
ids rejected and added, the citation accuracy and the findings whose citation
was corrected, how many paragraphs cite a finding before and after review, the
allele check of every marker, the genotypes whose rule now points to another
outcome, and then every changed path with the text before and after, so each
count can be checked by eye. `--json` prints
the same as JSON for a spreadsheet or an appendix. Typical use:

    python -m backend.services.experiment diff curation/runs/<run_id>/draft.json data/catalog/pipeline/<trait_id>.json
    python -m backend.services.experiment diff curation/first-pass/manual/<trait_id>.json data/catalog/manual/<trait_id>.json

`python -m backend.services.experiment report --out curation/report.md`
reads `effort.csv`, `readability.csv`, every `run.json`, every approved entry
of both catalogs together with its first pass, and prints one markdown table
per measure:

- active minutes per trait and method, by phase, and the totals per method;
- the mean readability score per trait and method, with whether every rating
  was blind;
- every pipeline run: drafter, seconds, check errors and warnings, failures;
- first pass versus approved entry per trait and method, with the counts
  above. A pipeline entry's first pass is the `draft.json` of the run its
  provenance names (else the newest run of the trait, else
  `curation/drafts/<trait_id>.json`); a manual entry's is
  `curation/first-pass/manual/<trait_id>.json`, and a manual entry without
  that copy has no row;
- outcome agreement: every DNA fixture named `*_traits.*` under
  `backend/tests/dna_samples` is evaluated against the manual and the pipeline
  entry of every trait present in both catalogs. The two entries name their
  outcome keys independently (`one_copy` in one may be `carrier` in the
  other, and may even count the other allele), so the keys are shown but not
  compared. The entries agree when they give the same result, which is the
  outcome's tone (`likely`, `less_likely`, `uncertain`) or `unavailable` or
  `educational`, and read the primary marker the same way (the rsid, its
  status and the genotype seen, for example `rs671 found AG`). Two entries
  with different primary markers therefore never agree, and the row shows
  why. Where they disagree, the table lists what each entry saw for every
  marker.

An input that does not exist yet gives an empty table; a malformed row is
listed under "Problems" and skipped. The report is rebuilt from the saved
files, so it can be regenerated at any time and after every trait.

## How to read the numbers

Minutes are self-reported active time. Slot counts count edits, not their
weight: a one-word fix and a rewrite are both one changed slot, which is why
the per-path listing is kept. A rejected finding is one the first pass had
and you did not keep; a wrong phenotype shows as a changed
`findings[...].phenotype`.

Paragraphs are matched by title within their block, so inserting or deleting
a paragraph counts only that paragraph. A paragraph whose title you changed is
paired, in order, with a paragraph of the same block whose title is new, and
counts as one changed title. If you retitle one paragraph and insert another
in the same block, the pairing may join the wrong two; the per-path listing
shows it, and the counts are then off by the paragraph's texts.

**Citation accuracy** is the share of first-pass findings that survived review
with a correct citation: kept under the same id with the same `source_id`,
`locator` and `quote`. The denominator is every finding of the first pass, so a
rejected finding counts as inaccurate; a finding kept but pointed at another
source, place or passage is listed as "citations corrected" (its statement may
be reworded without affecting this measure; that shows as a changed text
slot). Next to it, "paragraphs citing a finding" gives how many titled
paragraphs cite at least one finding in the first pass and in the approved
entry; the roadmap's target for a pipeline draft is every paragraph.

**Allele correctness** is judged per marker, first pass against approved
entry, on two things: the studied allele pair of the marker and the effect
allele, which is the set of alleles named by the findings on that marker (the
allele the outcome counts). The verdict is `unchanged` when both stayed,
`reverse strand` when both became their complements (A and T, C and G
swapped), `changed` otherwise, and `added` or `removed` for a marker only one
version has. An A/T or C/G pair is its own complement, so for such a marker a
strand error shows only through the effect allele, and a swapped effect allele
is reported as `reverse strand` although it may simply be the wrong allele;
check the paper. "Alleles changed" still
lists the markers whose pair differs.

The outcome agreement is the downstream measure: the same file, the same
trait, two reviewed entries, one answer or two.

## Limitations to state in the thesis

- One curator. The same person writes, reviews, approves and rates.
- Familiarity with the five original traits. Their manual times are not the
  times of a first encounter; only the pre-registered traits are.
- No blinding except on the readability score. You know which method produced
  the entry you are reviewing and timing.
- Few traits, so the numbers are reported as counts and minutes with their
  context, not as statistics.
