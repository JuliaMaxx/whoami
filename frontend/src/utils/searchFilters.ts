import type {
  EvidenceLevel,
  OutcomeTone,
  RsidCatalogItem,
  TraitAnalysisSummary,
  TraitCatalogSummary,
  TraitCategory,
} from '../types/api';

export type AnalysisFilters = {
  query: string;
  likelihood: OutcomeTone | 'all';
  evidence: EvidenceLevel | 'all';
  category: TraitCategory | 'all';
};

export type TraitCatalogFilters = {
  query: string;
  category: TraitCategory | 'all';
  evidence: EvidenceLevel | 'all';
};

export type RsidCatalogFilters = {
  query: string;
  evidence: EvidenceLevel | 'all';
};

function normalize(value: string) {
  return value.trim().toLowerCase();
}

function matchesQuery(query: string, values: (string | null | undefined)[]) {
  const tokens = normalize(query).split(/\s+/).filter(Boolean);
  if (tokens.length === 0) {
    return true;
  }

  const haystack = values.filter(Boolean).join(' ').toLowerCase();
  return tokens.every((token) => haystack.includes(token));
}

export function hasObservedMarker(trait: TraitAnalysisSummary) {
  return trait.marker_statuses.some((marker) => marker.status !== 'missing');
}

export function filterAnalysisTraits(
  traits: TraitAnalysisSummary[],
  filters: AnalysisFilters,
) {
  return traits.filter((trait) => {
    if (!hasObservedMarker(trait)) {
      return false;
    }

    if (filters.likelihood !== 'all' && trait.tone !== filters.likelihood) {
      return false;
    }

    if (filters.category !== 'all' && trait.category !== filters.category) {
      return false;
    }

    if (
      filters.evidence !== 'all' &&
      trait.evidence_level !== filters.evidence
    ) {
      return false;
    }

    return matchesQuery(filters.query, [
      trait.trait_id,
      trait.name,
      trait.category,
      trait.description,
      trait.outcome_label,
      trait.tone,
      ...trait.marker_statuses.map((marker) => marker.rsid),
    ]);
  });
}

export function filterTraitCatalog(
  traits: TraitCatalogSummary[],
  filters: TraitCatalogFilters,
) {
  return traits.filter((trait) => {
    if (filters.category !== 'all' && trait.category !== filters.category) {
      return false;
    }

    if (
      filters.evidence !== 'all' &&
      trait.evidence_level !== filters.evidence
    ) {
      return false;
    }

    return matchesQuery(filters.query, [
      trait.id,
      trait.name,
      trait.category,
      trait.description,
      trait.simple_summary,
      trait.technical_summary,
      trait.evidence_level,
      ...trait.keywords,
      ...trait.search_terms,
    ]);
  });
}

export function filterRsidCatalog(
  rsids: RsidCatalogItem[],
  filters: RsidCatalogFilters,
) {
  return rsids.filter((rsid) => {
    if (
      filters.evidence !== 'all' &&
      rsid.evidence_level !== filters.evidence
    ) {
      return false;
    }

    return matchesQuery(filters.query, [
      rsid.rsid,
      rsid.gene,
      rsid.plain_english_summary,
      rsid.evidence_level,
    ]);
  });
}
