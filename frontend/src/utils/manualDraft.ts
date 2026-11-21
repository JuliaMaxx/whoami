import type {
  DraftEntry,
  DraftFinding,
  DraftMarker,
  DraftMeaning,
  DraftOutcome,
  DraftPlacement,
  DraftRule,
  DraftSection,
  DraftSource,
} from '../types/api';
import { genotypesOf, keepExistingLinks, nextId } from './entryFields';

// A manual entry as the editor holds it: the draft form with every list and
// group filled in (the API may leave empty ones out).
export type Section = Required<DraftSection>;
export type Marker = Omit<
  DraftMarker,
  'alleles' | 'placements' | 'genotype_meanings' | 'finding_ids'
> & {
  alleles: string[];
  placements: DraftPlacement[];
  genotype_meanings: DraftMeaning[];
  finding_ids: string[];
};
export type Outcome = Required<DraftOutcome>;

export type ManualDraft = Omit<
  DraftEntry,
  | 'keywords'
  | 'texts'
  | 'markers'
  | 'interpretation'
  | 'evidence'
  | 'limitations'
  | 'citations'
> & {
  keywords: string[];
  texts: {
    description: string;
    simple_summary: string;
    technical_summary: string;
    model_limit_summary: string;
    layers: { simple: Section[]; genetic: Section[]; technical: Section[] };
    practical_takeaway: Section[];
    research_spotlight: Section[];
  };
  markers: Marker[];
  interpretation: {
    strategy: 'decision_table' | 'educational';
    primary_marker: string;
    rules: DraftRule[];
    outcomes: Record<string, Outcome>;
  };
  evidence: { sources: DraftSource[]; findings: DraftFinding[] };
  limitations: string[];
  citations: Record<string, string[]>;
};

export const UNAVAILABLE = 'unavailable';
export const EDUCATIONAL = 'educational';

// A result per number of copies of the counted allele, keyed as the
// pipeline keys them; two may share a label ("Slow" for none and one copy).
export const COPY_KEYS = ['no_copies', 'one_copy', 'two_copies'] as const;
export const COPY_WORDS: Record<string, string> = {
  no_copies: 'No copies',
  one_copy: 'One copy',
  two_copies: 'Two copies',
};

// How many copies of `allele` a genotype ("AG") has.
export function copiesOf(genotype: string, allele: string) {
  return [...genotype].filter((letter) => letter === allele).length;
}

// The allele whose copies the rows count: each row's result is the one for
// its number of copies. '' while none fits (no allele chosen yet).
export function countedAllele(marker: Marker) {
  const rows = marker.genotype_meanings;
  return (
    marker.alleles.find(
      (allele) =>
        allele &&
        rows.length > 0 &&
        rows.every(
          (row) => row.outcome === COPY_KEYS[copiesOf(row.genotype, allele)],
        ),
    ) ?? ''
  );
}

// Each row of the marker pointed at the result for its number of copies of
// `allele` ('' clears them).
export function withCountedAllele(marker: Marker, allele: string): Marker {
  return {
    ...marker,
    genotype_meanings: marker.genotype_meanings.map((row) => ({
      ...row,
      outcome: allele ? COPY_KEYS[copiesOf(row.genotype, allele)] : null,
    })),
  };
}

// The tone of each copy result, by the pipeline's rule: two copies likely,
// none less likely, one copy like the side whose label it shares, else
// uncertain. Not a choice the curator makes.
function copyTones(
  outcomes: ManualDraft['interpretation']['outcomes'],
): ManualDraft['interpretation']['outcomes'] {
  if (!COPY_KEYS.every((key) => key in outcomes)) {
    return outcomes;
  }
  const label = (key: string) => outcomes[key].label.trim().toLowerCase();
  const tones: Record<string, Outcome['tone']> = {
    no_copies: 'less_likely',
    two_copies: 'likely',
    one_copy:
      label('one_copy') === label('two_copies')
        ? 'likely'
        : label('one_copy') === label('no_copies')
          ? 'less_likely'
          : 'uncertain',
  };
  return Object.fromEntries(
    Object.entries(outcomes).map(([key, outcome]) => [
      key,
      key in tones && outcome.tone !== tones[key]
        ? { ...outcome, tone: tones[key] }
        : outcome,
    ]),
  );
}

function sections(list: DraftSection[] | undefined): Section[] {
  return (list ?? []).map((section) => ({
    ...section,
    finding_ids: section.finding_ids ?? [],
  }));
}

export function normalizeDraft(draft: DraftEntry): ManualDraft {
  const texts = draft.texts;
  const interpretation = draft.interpretation;
  return {
    ...draft,
    keywords: draft.keywords ?? [],
    texts: {
      description: texts?.description ?? '',
      simple_summary: texts?.simple_summary ?? '',
      technical_summary: texts?.technical_summary ?? '',
      model_limit_summary: texts?.model_limit_summary ?? '',
      layers: {
        simple: sections(texts?.layers?.simple),
        genetic: sections(texts?.layers?.genetic),
        technical: sections(texts?.layers?.technical),
      },
      practical_takeaway: sections(texts?.practical_takeaway),
      research_spotlight: sections(texts?.research_spotlight),
    },
    markers: (draft.markers ?? []).map((marker) => ({
      ...marker,
      alleles: marker.alleles ?? [],
      placements: marker.placements ?? [],
      genotype_meanings: marker.genotype_meanings ?? [],
      finding_ids: marker.finding_ids ?? [],
    })),
    interpretation: {
      strategy: interpretation?.strategy ?? 'decision_table',
      primary_marker: interpretation?.primary_marker ?? '',
      rules: interpretation?.rules ?? [],
      outcomes: Object.fromEntries(
        Object.entries(interpretation?.outcomes ?? {}).map(([key, outcome]) => [
          key,
          { ...outcome, finding_ids: outcome.finding_ids ?? [] },
        ]),
      ),
    },
    evidence: {
      sources: draft.evidence?.sources ?? [],
      findings: draft.evidence?.findings ?? [],
    },
    limitations: draft.limitations ?? [],
    citations: draft.citations ?? {},
  };
}

export function emptyOutcome(tone: Outcome['tone'] = 'likely'): Outcome {
  return {
    tone,
    label: '',
    headline: '',
    headline_tooltip: '',
    card_tooltip: '',
    outcome_summary: '',
    finding_ids: [],
  };
}

export function emptyMarker(): Marker {
  return {
    rsid: '',
    gene: '',
    summary: '',
    alleles: [],
    placements: [],
    genotype_meanings: [],
    finding_ids: [],
  };
}

export function emptySource(draft: ManualDraft): DraftSource {
  return {
    id: nextId('S', allEvidenceIds(draft)),
    name: '',
    url: '',
    reference: '',
    notes: '',
    doi: null,
    pmid: null,
  };
}

export function emptyFinding(draft: ManualDraft): DraftFinding {
  return {
    id: nextId('F', allEvidenceIds(draft)),
    source_id: draft.evidence.sources[0]?.id ?? '',
    statement: '',
    locator: '',
    support: 'context',
    quote: null,
  };
}

export function allEvidenceIds(draft: ManualDraft) {
  return [
    ...draft.evidence.sources.map((source) => source.id),
    ...draft.evidence.findings.map((finding) => finding.id),
  ];
}

// The rules follow the primary marker's genotype rows: each row's result is
// the rule for that genotype.
export function rulesFrom(draft: ManualDraft): DraftRule[] {
  if (draft.interpretation.strategy !== 'decision_table') {
    return [];
  }
  const primary = draft.markers.find(
    (marker) =>
      marker.rsid.toLowerCase() ===
      draft.interpretation.primary_marker.toLowerCase(),
  );
  return (primary?.genotype_meanings ?? [])
    .filter((meaning) => meaning.outcome)
    .map((meaning) => ({
      genotype: meaning.genotype,
      outcome: meaning.outcome ?? '',
    }));
}

// After a change to markers or results: the rules rebuilt from the primary
// marker's rows, the copy results' tones from their labels, and links of
// fields that are gone dropped with them.
export function settle(draft: ManualDraft): ManualDraft {
  const next = {
    ...draft,
    interpretation: {
      ...draft.interpretation,
      rules: rulesFrom(draft),
      outcomes: copyTones(draft.interpretation.outcomes),
    },
  };
  return keepExistingLinks(next);
}

// The genotype rows of a marker after its alleles changed: rows of genotypes
// that still exist keep their text; new ones start empty. While an allele is
// being retyped (not two different letters yet) the rows stay as they are.
export function syncedRows(marker: Marker): DraftMeaning[] {
  const genotypes = genotypesOf(marker.alleles);
  if (genotypes.length === 0) {
    return marker.genotype_meanings;
  }
  return genotypes.map(
    (genotype) =>
      marker.genotype_meanings.find((row) => row.genotype === genotype) ?? {
        genotype,
        meaning: '',
        effect: '',
        outcome: null,
      },
  );
}
