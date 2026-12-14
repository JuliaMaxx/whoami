# Pipeline measurements

Recorded runs for the thesis, newest stage last. Each row is one run of
`backend.services.research` from the current code; times are wall-clock
seconds of every step before drafting (the network, the RefSNP cache, the
findings and the sentence scan).

## Stage 2: research without a model (2026-11-18)

Three variants per trait, no model, `--no-llm`:

- **full**: the seed in `curation/seeds.json`;
- **no PMID**: the same seed without its listed papers and without the
  effect's PMID, so the run picks the paper itself;
- **minimal**: name, category, rsIDs and the three results only (no
  synonyms, keywords, GWAS terms, phenotype terms or PMIDs).

Second measurement (after the abstract fallback of the paper pick and a
second retry for a busy Europe PMC):

| Trait | Variant | Research s | Evidence | Snippets | Effect's paper |
|---|---|---|---|---|---|
| Alcohol flush | full | 90 | strong | 5 | 2562960 (curator's) |
| Alcohol flush | no PMID | 25 | strong | 5 | 2562960, picked |
| Alcohol flush | minimal | 22 | moderate | 5 | 2562960, picked |
| Lactose | full | 33 | moderate | 5 | 11788828 (curator's) |
| Lactose | no PMID | 103 | moderate | 5 | 23028602, picked (abstract fallback) |
| Lactose | minimal | 25 | moderate | 1 | none found |
| Caffeine | full | 203 | moderate | 5 | 16522833 (curator's) |
| Caffeine | no PMID | 90 | moderate | 5 | 29509641, picked |
| Caffeine | minimal | 83 | moderate | 5 | 29509641, picked |
| Eye colour | full | 128 | strong | 5 | 18252222 (curator's) |
| Eye colour | no PMID | 108 | strong | 5 | 18252222, picked |
| Eye colour | minimal | 86 | strong | 5 | 18252222, picked |
| Bitter taste | full | 112 | strong | 5 | 12595690 (curator's) |
| Bitter taste | no PMID | 96 | strong | 0 | none: every Europe PMC search answered 503 |
| Bitter taste | minimal | 29 | strong | 0 | none: every Europe PMC search answered 503 |

In the first measurement of the same day, bitter taste picked 20594349 in
both variants, and the minimal alcohol flush and eye colour runs failed on
Europe PMC 503s.

What the numbers say:

- **Evidence levels** match the plan for every full seed: strong for alcohol
  flush, eye colour and bitter taste (a genome-wide GWAS row of the deciding
  marker for the trait), moderate for lactose and caffeine (no such row, but
  many papers). Without synonyms, alcohol flush falls to moderate: its GWAS
  row is reported as "Alcohol flushing", which only the synonym matches.
- **Run time** is the network. The same code took 6-203 s; single Europe PMC
  searches took 1-47 s and several answered HTTP 503 even after two retries.
  The plan's target of under 30 s holds only when Europe PMC is quick.
- **Minimal lactose** finds no paper: dbSNP places rs4988235 in MCM6, the
  papers call the gene LCT, and "lactose" or "digestion" with rs4988235 or
  MCM6 is rare in titles and abstracts. A synonym ("lactase persistence")
  fixes it, as the no-PMID run shows. The GWAS Catalog maps every row of
  rs4988235 to MCM6 too, so there is no second gene name to use.
- **Risks to state in the thesis.** A curator's GWAS term counts for the
  deciding marker's rows, so a term that names a neighbouring measure
  ("caffeine consumption" for caffeine processing speed) would make a row of
  that measure "strong" evidence; rs762551 has no such row today. One
  generic trait word is enough for a picked paper ("alcohol" in "ALDH2 and
  alcohol-related cancer"); the editor's warning makes the admin read it.

Runs from before Stage 2 can still be resumed, but their saved responses
lack the GWAS lookup by rsID and use the old literature query, so a resumed
draft gets the papers' evidence level at most; the run says so. Draft such a
trait again for its full evidence.

## Stage 3: the model writes the friendly text (2026-11-18)

llama3.1:8b on the CPU, temperature as configured, from the saved responses
of the Stage 3 runs (`resume`, so only the drafter differs; no reply cache).
The slot tally counts the model's slots (18 per trait: three per result,
three summaries, five sections, one marker summary; lactose has a second
marker): kept, or fallen back to the template once every sentence was
dropped.

| Trait | Draft s | Tokens written | Tokens/s | Slots kept | Fell back | Sentences dropped |
|---|---|---|---|---|---|---|
| Alcohol flush | 103 | 665 | 6.5 | 15 | 3 | headline label 2, repeat 3 |
| Bitter taste | 91 | 601 | 6.6 | 18 | 0 | repeat 2 |
| Caffeine | 113 | 711 | 6.3 | 16 | 2 | headline label 1, numbers 1, repeat 2 |
| Eye colour | 109 | 691 | 6.4 | 17 | 1 | numbers 1, repeat 2 |
| Lactose | 109 | 710 | 6.5 | 17 | 2 | headline label 2 |
| **All** | | | | **83 of 91** | **8 (9 %)** | |

- **Time**: 91-113 s per draft (prompt about 1,600 tokens, reply 600-710
  tokens at 6.3-6.6 tokens/s), within the plan's 2-3 minutes. The research
  before it took 77-278 s, all of it network.
- **Fallbacks**: 8 of 91 model slots (9 %), within the plan's one in ten,
  so no one-slot re-ask was built for llama3.1:8b (it was built later
  for the chosen model; see the last section). Five of them are headlines that did not
  use the result's word ("You process caffeine quickly" for "Fast"); they
  read "Your result: Fast.".
- **No repeated sentences** reach a page: the checks drop them. Two results
  with the same label may share a text, since a reader only sees their own.
- **Lactose** had a check error in this run: its seed paper (PMID 11788828)
  was not fetched (a Europe PMC failure); it blocks approval until the run is
  repeated.
- Not measured here, for the admin: the slots edited before approval (the
  plan's target is three per trait at most) and whether caffeine reads well.

What the checks cannot see, for the thesis: "in between" said in other
words (lactose one copy: "not as much as someone with two copies"; alcohol:
"a bit slower" for one copy), and a dropped sentence can leave the next one
pointing at nothing ("This enzyme is responsible ..."). Both fall to the
admin's review. After the review of this stage, gene and star-allele names
("CYP1A2*1F", "P450 1A2") no longer count as numbers, which caused the
second case for caffeine.

First attempts on the same day, kept for the record: with the results last
in the schema and a vaguer headline instruction, 5 of 18 caffeine slots fell
back (all three headlines said "You have no copies of the A allele"), and
then, with "write a headline that says slow", the model wrote one-word
headlines ("slow"), which the code now refuses as not a sentence.

Caffeine, as drafted (no admin edits):

> **no copies / one copy (Slow):** You process caffeine slowly. *Why:* Your
> body takes longer to break down caffeine because of the CYP1A2 gene. *What
> it means:* You may feel the effects of caffeine for a longer time.
>
> **two copies (Fast):** Your result: Fast. *Why:* Your body breaks down
> caffeine faster because of the CYP1A2 gene. *What it means:* You may feel
> the effects of caffeine for a shorter time.
>
> **Genetic layer:** The CYP1A2 gene has two alleles: C and A. If you have
> two copies of the C allele, you process caffeine slowly. If you have one
> copy of the A allele, you also process caffeine slowly. If you have two
> copies of the A allele, you process caffeine quickly.

## Stage 4: choosing the model (2026-11-18)

The Stage 3 prompt on caffeine and eye colour with four local models, from
the same saved runs (`resume`), temperature 0, so only the model differs.
Times are from runs with nothing else on the machine (the first llama3.1:8b
and qwen2.5:7b runs overlapped the model downloads and were repeated). The
slot tallies were re-scored offline with the final checks (each saved reply
served again through a fake transport), so every model is judged by the
same rules. 18 model slots per trait.

| Model | Caffeine draft s | Eye colour draft s | Tokens/s | Fell back (of 36) | Reading |
|---|---|---|---|---|---|
| llama3.1:8b | 107 | 86 | 6.7-7.1 | 1 | fluent; same tooltip for all eye results; "darker eyes ... harder time seeing in low light" (wrong) |
| **qwen2.5:7b** | 115 | 71 | 7.2-9.9 | 4 (headlines) | clearest overall, with errors the admin must fix (see below); advice sentences ("might need to limit their intake", "enjoy more"), dropped by the final checks |
| gemma3:4b | 56 | 52 | 11.4-11.5 | 7 (6 headlines) | plain and generic; reversed fact ("the G allele increases melanin production, leading to darker eyes"); bare labels as headlines |
| llama3.2:3b | 58 | 40 | 10.8-14.1 | 3 | copies the style example ("your body clock run a little slow"); "fast ... more alert, slow ... tired or sluggish" (wrong) |

Decision: **qwen2.5:7b** is the default (`LLMConfig.model`;
`WHOAMI_LLM_MODEL` overrides it). It writes the clearest text overall at
the speed of the 8B model, with errors the admin must fix; its four fallbacks are headlines that
were the bare label ("Darker eyes") and read "Your result: Darker eyes.",
which says the same. The 3-4B models are twice as fast but either generic
(gemma3:4b) or wrong (llama3.2:3b): the plan's risk "fluent, shallow text"
is real at this size. This is the measurement's recommendation; the admin
confirms it after reading the drafts, kept as text in
`thesis-material/curation/samples/stage4/<trait>.<model>.md` (outside the
repository; the clean reruns overwrite the
first llama3.1:8b and qwen2.5:7b caffeine files and llama3.1:8b eye colour).

Errors in the qwen2.5:7b drafts that no check can see, for the admin's
review (from the Stage 4 review): in eye colour, "the rs12913832 marker
affects the expression of this gene" (it regulates OCA2, which is never
named), a one-copy tooltip that gives the G allele as the cause of darker
eyes, "the G allele leading to blue eyes" without saying that two copies are
needed, the stroma described as "the colored tissue", and an invented "eyes
stand out more in a crowd"; prompt wording copied into headings ("The enzyme
behind it" over a section about a gene that is no enzyme). In caffeine, "AA
have more of this enzyme" simplifies inducibility. llama3.1:8b's eye draft
is worse (the same tooltip for all three results, "darker eyes ... harder
time seeing in low light"), so qwen2.5:7b stays the pick.

The first qwen2.5:7b eye colour run, while models were being downloaded,
sent nothing for 30 minutes and fell back to the template (3,254 s); the
rerun on an idle machine took 71 s. Single runs: qwen2.5:7b wrote 7.2
tokens/s for caffeine and 9.9 for eye colour.

Temperature 0 does not make Ollama on the CPU fully repeatable: two
llama3.1:8b caffeine runs wrote 706 and 717 tokens. The tally and the times
above are single runs.

The Arc 140T GPU was not tried: Ollama does not support Intel GPUs out of
the box, and the plan keeps it only if it installs cleanly.

From here on the model (qwen2.5:7b) and the prompt (`curation/prompts`, its
version in every run's `run.json`) stay fixed for every measured run.

Caffeine by qwen2.5:7b, as drafted:

> **no copies / one copy (Slow):** You process caffeine slowly. *Why:* Your
> copies of the CYP1A2 gene make less of the enzyme that breaks down
> caffeine, so it stays in your body longer. *What it means:* You might feel
> the effects of caffeine for a longer time and could be more sensitive to
> its effects.
>
> **two copies (Fast):** Your result: Fast. *Why:* Your copies of the CYP1A2
> gene make more of the enzyme that breaks down caffeine, so it leaves your
> body faster. *What it means:* You might feel the effects of caffeine for a
> shorter time and could be less sensitive to its effects.

## Stage 5: is a queue needed? (2026-11-18)

The plan's first check, done live: the backend was started with
`WHOAMI_CURATOR=1`, a research request for bitter taste was sent, and the
connection was closed after 5 s, as a closed tab does. The run went on in
its worker thread (`run_in_threadpool` in `routes/curator.py`) and wrote
`drafts/bitter_taste.json` 210 s after the connection closed (run time
213 s, without the model, while other model runs used the CPU).

Decision: no queue. Closing the page does not stop a run, and the draft
appears in the list when the page is opened again (an existing draft is
kept unless "Overwrite" is ticked, so an edited draft is never lost). The
research page now says that the page may be closed. A run takes 2-6
minutes, of which the model draft is under 2 and the rest is the network, so
the plan's "under about three minutes" holds only when Europe PMC is quick;
queuing several traits at once is left out, as the plan allows (speed over a
queue).

## The chosen model on all five traits, and the headline re-ask (2026-11-18)

Stage 3's limit (at most one model slot in ten falls back) was measured on
llama3.1:8b. With qwen2.5:7b, the chosen model, the five traits from the same
saved runs let **10 of 91** slots fall back (11 %), nine of them headlines
that were the bare label ("Darker eyes", "Flushes"). That is past the limit,
so the plan's one-slot re-ask was built, in a cheap form: one short second
call per draft for the failed headlines only (the trait and their labels,
about 120 prompt tokens and 15-50 tokens back, 2-7 s), not a second read of
the whole prompt. The headline check also learned stems ("flushing" for
"Flushes", "digest lactose" for "Digests lactose"; a synonym such as
"quickly" for "Fast" still fails).

| Trait | Draft s (with re-ask) | Fell back, before | Fell back, final | Headlines (final) |
|---|---|---|---|---|
| Alcohol flush | 84 | 3 | 2 | "Your result: No flush." / "You experience alcohol flush reaction." |
| Bitter taste | 70 | 1 | 1 | "You are probably a non-taster." / "... a medium taster." / "... a taster." |
| Caffeine | 84 | 1 | 1 | "You process caffeine slowly." / "Your result: Fast." |
| Eye colour | 83 | 3 | 1 | "You may have darker eyes." / "You likely have blue eyes." (re-asked) |
| Lactose | 94 | 2 | 0 | "You are probably lactose intolerant." / "You digest lactose well." |
| **All** | | **10 of 91** | **5 of 91 (5 %)** | |

"Final" is the saved replies of the re-ask runs re-scored offline with the
final checks (the stem rule, and after the Stage 6 review the rules that a
label's words stand together, that no negation such as "not" precedes them
and that "no" is a whole word, came after those runs). Offline, a headline
that only the final rules refuse cannot be asked again (the saved re-ask
reply answered other keys): alcohol's "You do not experience alcohol flush
reaction." is refused for "No flush" and reads "Your result: No flush.";
live, it would be re-asked. The drafts are kept in
`thesis-material/curation/samples/final/<trait>.qwen2.5_7b.md` (outside the
repository). Lactose still has the check
error of its unfetched seed paper (a Europe PMC failure of that run).

## Research sentences: statistical-method talk ranked lower (2026-11-19)

The alcohol flush run `alcohol_flush-20261119T104435Z` sent the model two
sentences about how Cho et al. (2023) did their statistics, at ranks 4 and 8
of the twelve research sentences. `sentences.snippet_score` now takes 5 off a
sentence that talks statistical method (`sentences.METHOD`: "power to
detect", "statistical power", "instrumental variable", "as an IV" or "genetic
IV", "Mendelian randomization"). Ranked again offline from the run's saved
responses (no model, no network):

| Rank | Before | After |
|---|---|---|
| 1-3 | unchanged | unchanged |
| 4 | Cho 2023: "However, we observed that the power to detect causal effects was generally attenuated ..." (6.2) | Crabb 1989 title and abstract (was 5) |
| 5-7 | Crabb 1989, Thomasson 1993, Rwere 2024 conclusions | Thomasson 1993, Rwere 2024 conclusions, Yokoyama 2021 (each one up) |
| 8 | Cho 2023: "... more precise when using the rs671 genotype as an IV ..." (5.2) | Seo 2019 (was 10) |
| 9-10 | Yokoyama 2021, Seo 2019 | Jin 2015, Tanner 2015 (each up) |
| 11-12 | Jin 2015, Tanner 2015 | new: Rwere 2024, enzyme activity of two new variants (4.3); Cho 2023 conclusion "ALDH2-rs671 and ADH1B-rs1229984 are associated with alcohol flushing" (4.2) |

The rankings of the eye colour, caffeine, lactose and bitter taste runs of
the same day are unchanged. The off-topic sentences (rank 2, heart disease;
the last one before, a list of other ALDH diseases) were left alone: one run
is not enough to tune on.
