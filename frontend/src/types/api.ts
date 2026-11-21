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

// Curator contract (mounted only when the backend runs with WHOAMI_CURATOR=1).
// Entry types keep the generated "Entry*" prefix where a public view type of
// the same name already exists above (Section, GenotypeMeaning, Marker).
export type CuratorStatus = components['schemas']['CuratorStatus'];
export type CatalogStatus = components['schemas']['CatalogStatus'];
export type EntrySummary = components['schemas']['EntrySummary'];
export type EntryLocation = EntrySummary['location'];
export type EntryState = EntrySummary['state'];
export type EntryDetail = components['schemas']['EntryDetail'];
export type TraitEntry = components['schemas']['TraitEntry-Output'];
export type EntrySection = components['schemas']['Section'];
export type EntryMarker = components['schemas']['Marker'];
export type EntryGenotypeMeaning = components['schemas']['GenotypeMeaning'];
export type EntryOutcome = components['schemas']['Outcome'];
export type EntryEvidence = components['schemas']['Evidence'];
export type EvidenceSource = components['schemas']['Source'];
export type Finding = components['schemas']['Finding'];
export type CheckItem = components['schemas']['CheckItem'];
export type SaveEntryRequest = components['schemas']['SaveEntryRequest'];
export type ApproveRequest = components['schemas']['ApproveRequest'];
export type ApproveResponse = components['schemas']['ApproveResponse'];
export type ResearchRequest = components['schemas']['ResearchRequest'];
export type ResearchResponse = components['schemas']['ResearchResponse'];
export type RunRecord = components['schemas']['RunRecord'];
export type StepRecord = components['schemas']['StepRecord'];
export type ModelInfo = components['schemas']['ModelInfo'];
export type RunSummary = components['schemas']['RunSummary'];
export type RedraftRequest = components['schemas']['RedraftRequest'];
// Input and output schemas of these models are the same shape.
export type Seed = components['schemas']['Seed-Output'];
export type Effect = components['schemas']['Effect-Output'];
export type Result = components['schemas']['Result'];
export type Results = components['schemas']['Results'];
export type RefSnpInfo = components['schemas']['RefSnpInfo'];
export type AlleleChoice = components['schemas']['AlleleChoice'];
export type Suggestion = components['schemas']['Suggestion-Output'];
export type SuggestionKind = Suggestion['kind'];
export type SuggestionEvidence = components['schemas']['SuggestionEvidence'];
export type DiscoverRequest = components['schemas']['DiscoverRequest'];
export type DiscoverResponse = components['schemas']['DiscoverResponse'];
export type SaveSeedRequest = components['schemas']['SaveSeedRequest'];
export type ValidationError = components['schemas']['ValidationError'];
