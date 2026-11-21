// Field paths and links, as backend/models/trait.py names them
// (field_groups): "texts.layers.simple[0].body", "markers.rs671.alleles",
// "markers.rs671.genotypes.AG.meaning", "outcomes.fast.headline",
// "rules.AG", "limitations[2]". The `citations` block maps such a path to
// the ids of whole sources or of findings (a place in a source).

export type Citations = Record<string, string[]>;

type SectionLike = { title: string; body: string; finding_ids?: string[] };

// What TraitEntry and DraftEntry share, as far as paths and links go.
export type EntryLike = {
  texts: {
    layers: {
      simple: SectionLike[];
      genetic: SectionLike[];
      technical: SectionLike[];
    };
    practical_takeaway: SectionLike[];
    research_spotlight: SectionLike[];
  };
  markers: {
    rsid?: string;
    placements?: { genome_build: string }[];
    genotype_meanings?: { genotype: string }[];
    finding_ids?: string[];
  }[];
  interpretation: {
    outcomes: Record<string, { finding_ids?: string[] }>;
    rules?: { genotype: string }[];
  };
  limitations?: string[];
  citations?: Citations;
};

export const SECTION_GROUPS = [
  'layers.simple',
  'layers.genetic',
  'layers.technical',
  'practical_takeaway',
  'research_spotlight',
] as const;
export type SectionGroup = (typeof SECTION_GROUPS)[number];

export const SECTION_GROUP_LABELS: Record<SectionGroup, string> = {
  'layers.simple': 'Simple layer',
  'layers.genetic': 'Genetic layer',
  'layers.technical': 'Technical layer',
  practical_takeaway: 'Practical takeaway',
  research_spotlight: 'Research spotlight',
};

export const OUTCOME_FIELDS = [
  'label',
  'headline',
  'headline_tooltip',
  'card_tooltip',
  'outcome_summary',
] as const;

export function sectionsIn<E extends EntryLike>(
  entry: E,
  group: SectionGroup,
): E['texts']['practical_takeaway'] {
  if (group.startsWith('layers.')) {
    const layer = group.slice(
      'layers.'.length,
    ) as keyof EntryLike['texts']['layers'];
    return entry.texts.layers[layer] as E['texts']['practical_takeaway'];
  }
  return entry.texts[group as 'practical_takeaway'];
}

export function withSections<E extends EntryLike>(
  entry: E,
  group: SectionGroup,
  sections: E['texts']['practical_takeaway'],
): E {
  if (group.startsWith('layers.')) {
    const layer = group.slice('layers.'.length);
    return {
      ...entry,
      texts: {
        ...entry.texts,
        layers: { ...entry.texts.layers, [layer]: sections },
      },
    };
  }
  return { ...entry, texts: { ...entry.texts, [group]: sections } };
}

export function sectionPath(group: SectionGroup, index: number) {
  return `texts.${group}[${index}]`;
}

// A marker's part of a path: "rs671" for "markers.rs671.gene".
export function markerKeyOf(marker: { rsid?: string }) {
  return (marker.rsid ?? '').trim().toLowerCase();
}

// A marker rests on at least one finding. While it has none, the first
// place in a source linked to one of its fields becomes that finding, so the
// curator does not link the same place twice.
export function withMarkerFinding<
  E extends EntryLike & { evidence: { findings: { id: string }[] } },
>(entry: E, path: string, id: string): E {
  if (!entry.evidence.findings.some((finding) => finding.id === id)) {
    return entry; // a whole source is not a finding
  }
  const index = entry.markers.findIndex(
    (marker) =>
      markerKeyOf(marker) !== '' &&
      path.startsWith(`markers.${markerKeyOf(marker)}.`) &&
      (marker.finding_ids ?? []).length === 0,
  );
  if (index < 0) {
    return entry;
  }
  return {
    ...entry,
    markers: entry.markers.map((marker, position) =>
      position === index ? { ...marker, finding_ids: [id] } : marker,
    ),
  };
}

// Every linkable path in groups, with the finding list that covers the whole
// group (a section's, a marker's or a result's own findings).
export function fieldGroups(entry: EntryLike): [string[], string[]][] {
  const groups: [string[], string[]][] = [
    [['name', 'keywords', 'evidence_level', 'evidence_rationale'], []],
    [
      [
        'texts.description',
        'texts.simple_summary',
        'texts.technical_summary',
        'texts.model_limit_summary',
      ],
      [],
    ],
  ];
  for (const group of SECTION_GROUPS) {
    sectionsIn(entry, group).forEach((section, index) => {
      const where = sectionPath(group, index);
      groups.push([
        [`${where}.title`, `${where}.body`],
        section.finding_ids ?? [],
      ]);
    });
  }
  for (const marker of entry.markers) {
    const key = markerKeyOf(marker);
    if (!key) {
      continue;
    }
    const where = `markers.${key}`;
    const paths = [
      `${where}.rsid`,
      `${where}.gene`,
      `${where}.summary`,
      `${where}.alleles`,
      ...(marker.placements ?? []).map(
        (placement) => `${where}.placements.${placement.genome_build}`,
      ),
    ];
    for (const meaning of marker.genotype_meanings ?? []) {
      if (meaning.genotype) {
        const genotype = `${where}.genotypes.${meaning.genotype}`;
        paths.push(`${genotype}.meaning`, `${genotype}.effect`);
      }
    }
    groups.push([paths, marker.finding_ids ?? []]);
  }
  for (const [key, outcome] of Object.entries(entry.interpretation.outcomes)) {
    groups.push([
      OUTCOME_FIELDS.map((field) => `outcomes.${key}.${field}`),
      outcome.finding_ids ?? [],
    ]);
  }
  const rules = entry.interpretation.rules ?? [];
  groups.push([
    rules
      .filter((rule) => rule.genotype)
      .map((rule) => `rules.${rule.genotype}`),
    [],
  ]);
  groups.push([
    (entry.limitations ?? []).map((_, index) => `limitations[${index}]`),
    [],
  ]);
  return groups;
}

export function fieldPaths(entry: EntryLike): string[] {
  return fieldGroups(entry).flatMap(([paths]) => paths);
}

// Linked by the citations block or by its group's finding list.
export function coverageOf(entry: EntryLike) {
  let linked = 0;
  let total = 0;
  for (const [paths, findings] of fieldGroups(entry)) {
    for (const path of paths) {
      total += 1;
      if (findings.length > 0 || (entry.citations?.[path]?.length ?? 0) > 0) {
        linked += 1;
      }
    }
  }
  return { linked, total };
}

// After a field was removed (a section, a marker, a genotype row): its links
// go with it. Links of fields that still exist are never touched.
export function keepExistingLinks<E extends EntryLike>(entry: E): E {
  const citations = entry.citations ?? {};
  const paths = new Set(fieldPaths(entry));
  const kept = Object.fromEntries(
    Object.entries(citations).filter(
      ([path, ids]) => paths.has(path) && ids.length > 0,
    ),
  );
  return Object.keys(kept).length === Object.keys(citations).length
    ? entry
    : { ...entry, citations: kept };
}

// Moves the links under one prefix to another: an rsID or a result key that
// changed ("markers.rs1." -> "markers.rs2.").
export function renameLinks(
  citations: Citations,
  from: string,
  to: string,
): Citations {
  if (from === to) {
    return citations;
  }
  return Object.fromEntries(
    Object.entries(citations).map(([path, ids]) =>
      path === from || path.startsWith(`${from}.`)
        ? [to + path.slice(from.length), ids]
        : [path, ids],
    ),
  );
}

// Section or limitation links after the list was reordered: `order[new] =
// old` position; a link of a position not in `order` (deleted) is dropped.
export function reorderLinks(
  citations: Citations,
  listPath: string,
  order: number[],
): Citations {
  const pattern = new RegExp(
    `^${listPath.replace(/[.[\]]/g, (c) => `\\${c}`)}\\[(\\d+)\\](.*)$`,
  );
  const next: Citations = {};
  for (const [path, ids] of Object.entries(citations)) {
    const match = pattern.exec(path);
    if (!match) {
      next[path] = ids;
      continue;
    }
    const position = order.indexOf(Number(match[1]));
    if (position >= 0) {
      next[`${listPath}[${position}]${match[2]}`] = ids;
    }
  }
  return next;
}

// The next free id like "S3" or "F12" among every source and finding id.
export function nextId(prefix: string, taken: Iterable<string>) {
  const used = new Set(taken);
  let number = 1;
  while (used.has(`${prefix}${number}`)) {
    number += 1;
  }
  return `${prefix}${number}`;
}

// The three genotypes of two alleles, as the backend writes them (sorted).
export function genotypesOf(alleles: string[]): string[] {
  const letters = alleles.map((allele) => allele.toUpperCase());
  if (
    letters.length !== 2 ||
    letters[0] === letters[1] ||
    !letters.every((letter) => 'ACGT'.includes(letter) && letter.length === 1)
  ) {
    return [];
  }
  const [first, second] = [...letters].sort();
  return [first + first, first + second, second + second];
}

// `order[new] = old`: the list after moving one item from `from` to `to`.
export function movedOrder(count: number, from: number, to: number) {
  const order = Array.from({ length: count }, (_, index) => index);
  const [item] = order.splice(from, 1);
  order.splice(to, 0, item);
  return order;
}

// A place in a source as the curator types it: stored as a finding.
export type PlaceInput = {
  source_id: string;
  locator: string;
  quote: string;
  statement: string;
  support: 'supports' | 'contradicts' | 'context';
};

type WithFindings = EntryLike & {
  evidence: { findings: { id: string; source_id: string }[] };
};

// Places the curator wrote (ids "F1", "F2"... from nextId): they can be
// changed and deleted. A pipeline's own findings ("f1") cannot.
export function isOwnPlace(id: string) {
  return /^F\d+$/.test(id);
}

// The finding `id` added, or replaced by what the curator typed.
export function withPlace<E extends WithFindings>(
  entry: E,
  id: string,
  place: PlaceInput,
): E {
  const finding = {
    id,
    source_id: place.source_id,
    locator: place.locator,
    statement: place.statement,
    support: place.support,
    quote: place.quote || null,
  } as unknown as E['evidence']['findings'][number];
  const exists = entry.evidence.findings.some((item) => item.id === id);
  return {
    ...entry,
    evidence: {
      ...entry.evidence,
      findings: exists
        ? entry.evidence.findings.map((item) =>
            item.id === id ? { ...item, ...finding } : item,
          )
        : [...entry.evidence.findings, finding],
    },
  };
}

// The finding `id` gone, with every link to it: fields' links and the lists
// of sections, markers and results.
export function withoutFinding<E extends WithFindings>(
  entry: E,
  id: string,
): E {
  const drop = <T extends { finding_ids?: string[] }>(item: T): T =>
    item.finding_ids?.includes(id)
      ? {
          ...item,
          finding_ids: item.finding_ids.filter((other) => other !== id),
        }
      : item;
  let next: E = {
    ...entry,
    evidence: {
      ...entry.evidence,
      findings: entry.evidence.findings.filter((item) => item.id !== id),
    },
    citations: Object.fromEntries(
      Object.entries(entry.citations ?? {})
        .map(([path, ids]) => [path, ids.filter((other) => other !== id)])
        .filter(([, ids]) => ids.length > 0),
    ),
    markers: entry.markers.map(drop),
    interpretation: {
      ...entry.interpretation,
      outcomes: Object.fromEntries(
        Object.entries(entry.interpretation.outcomes).map(([key, outcome]) => [
          key,
          drop(outcome),
        ]),
      ),
    },
  };
  for (const group of SECTION_GROUPS) {
    next = withSections(
      next,
      group,
      sectionsIn(next, group).map(drop) as E['texts']['practical_takeaway'],
    );
  }
  return next;
}

// The links of the paths that start with one of `prefixes` ("texts.",
// "outcomes.") or are one of them ("name"): a group's share of `citations`.
export function linksUnder(
  citations: Citations | undefined,
  prefixes: string[],
) {
  return Object.fromEntries(
    Object.entries(citations ?? {}).filter(([path]) =>
      prefixes.some((prefix) => path === prefix || path.startsWith(prefix)),
    ),
  );
}

// `citations` with a group's share replaced by `saved`.
export function withLinksUnder(
  citations: Citations | undefined,
  prefixes: string[],
  saved: Citations,
): Citations {
  const own = linksUnder(citations, prefixes);
  return {
    ...Object.fromEntries(
      Object.entries(citations ?? {}).filter(([path]) => !(path in own)),
    ),
    ...saved,
  };
}

// What "↺ Reset section" of an editor group needs: the group's part of the
// entry (top-level keys and the links under `prefixes`) and how to put the
// saved part back. `after` tidies the entry afterwards (a manual draft's
// rules follow its markers).
export function groupReset<
  E extends { citations?: Citations },
  K extends keyof E,
>(
  entry: E,
  onChange: (update: (current: E) => E) => void,
  keys: K[],
  prefixes: string[],
  after: (next: E) => E = (next) => next,
) {
  const value = {
    parts: Object.fromEntries(keys.map((key) => [key, entry[key]])) as Pick<
      E,
      K
    >,
    links: linksUnder(entry.citations, prefixes),
  };
  return {
    value,
    apply: (saved: typeof value) =>
      onChange((current) =>
        after({
          ...current,
          ...saved.parts,
          citations: withLinksUnder(current.citations, prefixes, saved.links),
        }),
      ),
  };
}
