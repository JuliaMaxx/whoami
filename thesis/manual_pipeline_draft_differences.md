# Remaining differences between manual and pipeline trait drafts

Recorded on **2026-11-23**, after the result-wording and within-group consistency revisions. This document compares the six current manual drafts in `curation/drafts/` with the six corresponding pipeline drafts in `curation/drafts/pipeline/`. It records differences without correcting or harmonizing either set.

**Quotation convention:** blockquotes reproduce exact strings from the draft JSON fields identified beside them. Most are curator-written descriptions or paraphrases; they are **not presented as verbatim quotations from the underlying papers**. JSON excerpts preserve the selected field values, with formatting added for readability. Finding selectors such as `findings[f6]` refer to the finding ID, not its array index. An absent paper or field value is reported as an observation, never supplied with an invented quotation.

## What currently agrees

All six pairs agree on trait ID, display name, category, evidence grade, review status and interpretation strategy. Shared markers have matching allele sets and GRCh37/GRCh38 placements. All five decision-table pairs give the same genotype-selected result label, headline and tone, and the same unavailable-result content. Internal outcome keys and allele-array order can differ without changing those displayed results. Both photic-sneeze entries remain educational; their explanatory headlines differ.

## Overview

| Area | Remaining difference | Interpretation |
| --- | --- | --- |
| Caffeine research coverage | Pipeline includes Baggott nonreplication; manual does not. | Meaningful difference in evidence balance, not a reversed genotype result. |
| Rogers statistical summary | Manual explicitly records the baseline-adjusted result; pipeline emphasizes other analyses. | Different tests and emphasis; the quoted numbers are not necessarily contradictory. |
| Blond-hair supporting-source count | Manual 1; pipeline 2, despite Morgan appearing in both source lists. | Different retained evidence detail for the same paper. |
| Hair-curl supporting-source count | Manual 2; pipeline 3, with Eriksson included only in pipeline. | Different literature coverage. |
| Photic-sneeze marker scope | Manual 1 marker; pipeline 3 markers. | Different educational coverage; neither predicts the personal reflex. |
| Gene labels, outcome keys and bibliography | Equivalent locations use different labels; some identifiers are missing in one set. | Representation or completeness differences. |
| Style and explanatory depth | British versus American spelling, different paragraph counts and additional research topics. | Allowed editorial differences, not scientific contradictions. |

## 1. Caffeine: nonreplication is explicit only in pipeline

[Manual draft](../data/catalog/manual/caffeine_induced_anxiety_sensitivity.json) ? `evidence_rationale`:

> Curator assessment: repeated candidate-gene caffeine-challenge studies support a TT-associated increase in reported anxiety. Relatively small samples, subgroup significance, baseline adjustment, dose, habitual intake and mixed subjective results in the startle study limit confidence. Moderate describes the association evidence; individual predictive accuracy and clinical usefulness have not been established for this interpretation.

[Pipeline draft](../data/catalog/pipeline/caffeine_induced_anxiety_sensitivity.json) ? `evidence_rationale`:

> Moderate evidence for a candidate-gene association: Alsene, Childs and Rogers reported greater average caffeine-related anxiety in the rs5751876 TT group, but Baggott did not detect the association. Dose, habitual use and statistical qualifications limit interpretation. These studies do not establish a calibrated prediction of individual sensitivity or anxiety-disorder risk.

[Pipeline draft](../data/catalog/pipeline/caffeine_induced_anxiety_sensitivity.json) ? `evidence.findings[f23].statement`:

> With a 200 mg caffeine active control, the earlier rs5751876 anxiety association was not detected. Authors suggested sample size or participant characteristics as possible explanations; this is not proof of no effect.

[Pipeline draft](../data/catalog/pipeline/caffeine_induced_anxiety_sensitivity.json) ? `evidence.findings[f23] (selected fields)`:

```json
{
  "id": "f23",
  "source_id": "pmid_23420115",
  "support": "contradicts"
}
```

**Difference:** the pipeline draft includes Baggott et al. 2013 (PMID `23420115`) and records its failure to detect the earlier association. The manual draft contains neither that source nor a Baggott finding. It instead includes Domschke mixed subjective/startle findings and two review sources that pipeline does not include. This is an evidence-coverage observation, not proof that either genotype interpretation is false. The pipeline finding expressly qualifies the null result as not proving no effect.

The current application-generated evidence notes are:

| Manual | Pipeline |
| --- | --- |
| Reported in three included studies. | Reported in three included studies. One included study disagrees. |

These notes are derived from the finding `support` tags by [`evidence_note`](../backend/models/trait.py), rather than literal fields stored in the draft JSON.

## 2. Caffeine: Rogers analyses receive different emphasis

[Manual draft](../data/catalog/manual/caffeine_induced_anxiety_sensitivity.json) ? `evidence.findings[f6].statement`:

> The study found greater caffeine-induced anxiety susceptibility in rs5751876 TT; Discussion compares TT with CC and CT. After adjustment for baseline anxiety, the genotype-by-treatment interaction following 100 mg caffeine was significant (Table 3: P=0.002; corrected alpha=0.00625). Without baseline adjustment, the interaction was not significant (P=0.067). Grouping CC and CT is a catalog simplification, not a calibrated risk model.

[Pipeline draft](../data/catalog/pipeline/caffeine_induced_anxiety_sensitivity.json) ? `evidence.findings[f21].statement`:

> Initial caffeine-by-genotype P = 0.067; pooled TT-versus-CC/CT interaction P = 0.008 exceeded corrected alpha = 0.00625. Authors interpreted the overall pattern as supportive.

**Difference:** manual includes the baseline-adjusted interaction at `P=0.002`, together with the unadjusted `P=0.067`. Pipeline records `P=0.067` and the pooled comparison at `P=0.008`, but does not state the baseline-adjusted `P=0.002` result. These are differently specified analyses. The draft excerpts therefore support a finding of unequal statistical coverage, not a claim that the papers reported incompatible values for one identical test. No external reanalysis or significance adjudication was performed for this document.

## 3. Blond hair: Morgan is retained at different levels of detail

[Manual draft](../data/catalog/manual/blond_hair_association.json) ? `evidence.findings[f7].statement`:

> Blond hair was associated with over 200 variants, with a continuum from black through brown to blond. Figure 4 compares 39397 blond with 283920 brown/black participants.

[Manual draft](../data/catalog/manual/blond_hair_association.json) ? `evidence.findings[f7] (selected fields)`:

```json
{
  "id": "f7",
  "source_id": "morgan_2018",
  "support": "context",
  "rsid": null,
  "allele": null
}
```

[Pipeline draft](../data/catalog/pipeline/blond_hair_association.json) ? `evidence.findings[f13].statement`:

> GWAS Catalog association 35792924, indexing Morgan et al. 2018, reports an odds ratio of 1.659 per rs12821256 C allele for blond versus brown/black hair (p = 2e-308). This is a relative-odds association, not an absolute probability.

[Pipeline draft](../data/catalog/pipeline/blond_hair_association.json) ? `evidence.findings[f13] (selected fields)`:

```json
{
  "id": "f13",
  "source_id": "pmid_30531825",
  "support": "supports",
  "rsid": "rs12821256",
  "allele": "C"
}
```

**Difference:** both drafts list Morgan et al. 2018 (PMID `30531825`). Manual retains its broad hair-colour/polygenicity description as context. Pipeline additionally retains a marker-specific association record indexed in the GWAS Catalog as supporting evidence. Under the current counting policy this yields **one manual supporting source versus two pipeline supporting sources**. It reflects different retained findings, not two different counting formulas or disagreement about the direction of the C association.

## 4. Hair curl: Eriksson is included only in pipeline

[Manual draft](../data/catalog/manual/hair_curl_tendency.json) ? `evidence.findings[f2].statement`:

> Three Australian European-descent samples implicated TCHH in straight/wavy/curly morphology. Regional variants explained approximately 6% of variance, not 6% personal probability. Trichohyalin is expressed in the developing follicle inner root sheath.

[Pipeline draft](../data/catalog/pipeline/hair_curl_tendency.json) ? `evidence.sources[pmid_20585627] (selected fields)`:

```json
{
  "name": "Eriksson et al. 2010",
  "doi": "10.1371/journal.pgen.1000993",
  "pmid": "20585627"
}
```

[Pipeline draft](../data/catalog/pipeline/hair_curl_tendency.json) ? `evidence.findings[f5].statement`:

> Each A allele at rs17646946 was associated with about 0.29 points less curliness on a scale from 0 (straight) to 5 (very tight curls). The reported association score was 41.8, the negative base-10 logarithm of the p-value.

**Difference:** both drafts count Medland and Liu as supporting sources. Pipeline also includes the Eriksson association at rs17646946; manual does not include Eriksson in its hair-curl source list. Manual instead has Pospiech, Wu and Ho context. The resulting counts are **two manual versus three pipeline supporting sources**. Both now grade association evidence as strong and assign the same relative GG/AG/AA tendencies. The source-count difference is not a surviving grade mismatch.

## 5. Photic sneeze: one versus three research markers

[Manual draft](../data/catalog/manual/photic_sneeze_reflex.json) ? `markers (selected fields)`:

```json
[
  {
    "rsid": "rs10427255",
    "gene": "near ZEB2"
  }
]
```

[Manual draft](../data/catalog/manual/photic_sneeze_reflex.json) ? `interpretation.outcomes.educational.outcome_summary`:

> The association does not determine whether you experience light-triggered sneezing. This educational entry remains available whether or not your file contains this marker; any available genotype is shown only as context.

[Pipeline draft](../data/catalog/pipeline/photic_sneeze_reflex.json) ? `markers (selected fields)`:

```json
[
  {
    "rsid": "rs10427255",
    "gene": "Intergenic region near ZEB2"
  },
  {
    "rsid": "rs11856995",
    "gene": "Intergenic region near NR2F2"
  },
  {
    "rsid": "rs1032507",
    "gene": "LINC00971"
  }
]
```

[Pipeline draft](../data/catalog/pipeline/photic_sneeze_reflex.json) ? `interpretation.outcomes.educational.outcome_summary`:

> Research has linked these markers to light-triggered sneezing. This report does not determine whether you experience the reflex.

**Difference:** manual displays only rs10427255. Pipeline also displays rs11856995 and rs1032507 as research context. Consequently, marker totals and any available genotype-context displays differ. The manual text can discuss additional associated regions without adding them as displayed markers. Both entries explicitly decline to determine whether the user has the reflex; the extra pipeline markers do not produce an additional personal prediction.

## 6. Equivalent gene-location labels use different wording

| Trait / shared marker | Exact manual `gene` value | Exact pipeline `gene` value |
| --- | --- | --- |
| Blond Hair Association / `rs12821256` | `KITLG regulatory region` | `KITLG (upstream regulatory region)` |
| Hair Curl Tendency / `rs17646946` | `TCHHL1 / TCHH region` | `TCHHL1` |
| Photic Sneeze Reflex / `rs10427255` | `near ZEB2` | `Intergenic region near ZEB2` |

**Difference:** these fields alternate between a broader regional signpost and a more specific annotation. The shared marker coordinates agree. The surrounding explanations distinguish TCHHL1 from TCHH and do not establish a causal gene simply from proximity. This is a labeling convention difference, not a finding that the drafts locate the same marker on different chromosomes or builds.

## 7. Internal outcome keys differ while displayed results agree

[Manual draft](../data/catalog/manual/hair_curl_tendency.json) ? `interpretation.rules`:

```json
[
  {
    "genotype": "GG",
    "outcome": "higher_curl"
  },
  {
    "genotype": "AG",
    "outcome": "intermediate"
  },
  {
    "genotype": "AA",
    "outcome": "lower_curl"
  }
]
```

[Pipeline draft](../data/catalog/pipeline/hair_curl_tendency.json) ? `interpretation.rules`:

```json
[
  {
    "genotype": "GG",
    "outcome": "no_copies"
  },
  {
    "genotype": "AG",
    "outcome": "one_copy"
  },
  {
    "genotype": "AA",
    "outcome": "two_copies"
  }
]
```

Both drafts map GG to **Higher curl tendency**, AG to **Intermediate curl tendency**, and AA to **Lower curl tendency**, despite their different keys. Similar key differences occur in blond hair, caffeine anxiety and earwax. Hair Thickness already uses the same copy-count keys in both groups. This matters when comparing raw JSON or outcome identifiers; it does not mean a different visible result is selected.

## 8. Bibliographic identifiers are populated differently

[Manual draft](../data/catalog/manual/earwax_type.json) ? `evidence.sources[hori_2017] (selected fields)`:

```json
{
  "name": "Hori et al. 2017",
  "doi": null,
  "pmid": "30047321"
}
```

[Pipeline draft](../data/catalog/pipeline/earwax_type.json) ? `evidence.sources[pmid_30047321] (selected fields)`:

```json
{
  "name": "Hori et al. 2017",
  "doi": "10.13110/humanbiology.89.4.04",
  "pmid": "30047321"
}
```

[Manual draft](../data/catalog/manual/earwax_type.json) ? `evidence.sources[hori_2017].notes`:

> Reviewed content: PubMed abstract and bibliographic record. Rare Δ27 deletion and a reported exception to the usual rs17822931 mapping; DOI not verified.

**Hori difference:** both identify PMID `30047321`; manual leaves DOI null and explicitly records that it was not verified, while pipeline stores `10.13110/humanbiology.89.4.04`. This is unequal metadata completeness, not conflicting nonempty DOI values.

[Manual draft](../data/catalog/manual/photic_sneeze_reflex.json) ? `evidence.sources[langer_2010] (selected fields)`:

```json
{
  "name": "Langer, Beeli and Jäncke 2010",
  "doi": "10.1371/journal.pone.0009208",
  "pmid": "20169159"
}
```

[Pipeline draft](../data/catalog/pipeline/photic_sneeze_reflex.json) ? `evidence.sources[langer_2010] (selected fields)`:

```json
{
  "name": "Langer et al. 2010",
  "doi": "10.1371/journal.pone.0009208",
  "pmid": null
}
```

**Langer difference:** both store DOI `10.1371/journal.pone.0009208`; only manual also stores PMID `20169159`. Author-name and reference formatting also differ. The common DOI identifies the same paper in these records. Across all paired drafts, no conflicting nonempty DOI values were found for a shared PMID.

## 9. Allowed differences in coverage, depth and style

| Trait | Manual source count | Pipeline source count | Other coverage difference |
| --- | --- | --- | --- |
| Blond Hair Association | 7 | 6 | Manual adds Hysi and Branicki; pipeline adds MedlinePlus background. |
| Anxiety Response to Caffeine | 7 | 6 | Manual adds Domschke and reviews; pipeline adds Baggott and NCBI Gene background. |
| Earwax Type | 10 | 8 | Manual adds ear-canal/odour/deodorant sources; pipeline adds Kitano population/deletion context. |
| Hair Curl Tendency | 6 | 5 | Manual adds prediction, population and measured-curvature studies; pipeline adds Eriksson and Steinert. |
| Hair Thickness | 8 | 5 | Manual additionally discusses FGFR2, density/age measurements and a second EDAR variant. |
| Photic Sneeze Reflex | 8 | 6 | Manual adds Japanese-survey, nasal-recording and review material; pipeline displays extra research markers. |

These are counts of all listed sources, including context, not the displayed supporting-association counts. Section lengths, spotlight selection and the amount of explanation differ. Manual reader-facing prose uses British spelling; pipeline uses American spelling. For example:

[Manual draft](../data/catalog/manual/blond_hair_association.json) ? `texts.simple_summary`:

> This variant is one of many genetic contributors to hair colour. The result tells you whether you carry it and how many copies you have.

[Pipeline draft](../data/catalog/pipeline/blond_hair_association.json) ? `texts.model_limit_summary`:

> This report counts C copies at one marker. It does not combine other hair-color variants or predict whether your hair is blond, its exact shade or future color changes.

The exact excerpts illustrate **colour** versus **color** as well as different wording. These editorial differences were deliberately allowed; matching paragraph structure or identical source inventories is not required to obtain matching genotype-selected results.

## Interpretation and preservation record

The principal remaining candidate for substantive alignment is the caffeine account of nonreplication and statistical qualifications. Other listed differences primarily concern evidence extraction, educational scope, identifiers or presentation. None of these observations, by itself, establishes a false association or a reversed genotype result. The document is a comparison of saved drafts, not a new scientific validation of their cited literature.

Created this Markdown comparison only. All twelve trait JSON files and both trait-review logs were left unchanged. No findings, interpretations, metadata or evidence grades were corrected as part of documenting these differences.
