import type { components, operations } from './generated-api';

// Aliases over the generated contract. Field names follow the original pages
// where the meaning survived; replaced numbers became an evidence note, a
// markers-found count and an outcome tone.
export type TraitCategory =
  components['schemas']['TraitCatalogSummary']['category'];
export type EvidenceLevel =
  components['schemas']['TraitCatalogSummary']['evidence_level'];
export type OutcomeTone = components['schemas']['OutcomeContent']['tone'];
// Every route takes the same ?catalog= query parameter.
export type CatalogName = NonNullable<
  NonNullable<
    operations['read_traits_traits__get']['parameters']['query']
  >['catalog']
>;
export type TraitSource = components['schemas']['TraitSource'];
export type Section = components['schemas']['SectionView'];
export type GenotypeMeaning = components['schemas']['GenotypeMeaningView'];
export type OutcomeContent = components['schemas']['OutcomeContent'];
export type TraitMarker = components['schemas']['TraitMarker'];
export type MarkerAnalysis = components['schemas']['MarkerAnalysis'];
export type MarkerStatus = MarkerAnalysis['status'];
export type MarkerRole = MarkerAnalysis['role'];
export type TraitCatalogSummary = components['schemas']['TraitCatalogSummary'];
export type TraitCatalogDetail = components['schemas']['TraitCatalogDetail'];
export type TraitAnalysisSummary =
  components['schemas']['TraitAnalysisSummary'];
export type UploadSummary = components['schemas']['UploadSummary'];
export type AnalysisResponse = components['schemas']['AnalysisResponse'];
export type TraitAnalysisMetrics =
  components['schemas']['TraitAnalysisMetrics'];
export type TraitAnalysisDetail = components['schemas']['TraitAnalysisDetail'];
export type RsidCatalogItem = components['schemas']['RsidCatalogItem'];
export type RsidTraitLink = components['schemas']['RsidTraitLink'];
export type RsidDetail = components['schemas']['RsidDetail'];
export type SearchResult = components['schemas']['SearchResult'];
export type SearchResponse = components['schemas']['SearchResponse'];
