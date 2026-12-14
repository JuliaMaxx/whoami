import { API_BASE_URL } from '../config/env';
import type {
  ActiveRunInfo,
  ApproveRequest,
  ApproveResponse,
  CatalogName,
  CuratorStatus,
  DiscoverRequest,
  DiscoverResponse,
  DraftEntry,
  EntryDetail,
  EntryLocation,
  EntrySummary,
  FirstPassResponse,
  ModelInfo,
  NewDraftRequest,
  PreviewRequest,
  PreviewResponse,
  RedraftRequest,
  RefSnpInfo,
  ResearchRequest,
  ResearchResponse,
  RunRecord,
  RunSummary,
  SaveEntryRequest,
  SaveSeedRequest,
  Seed,
  TraitEntry,
  ValidationError,
} from '../types/api';

const CURATOR_URL = `${API_BASE_URL}/curator`;

// A failed curator request keeps the status and the backend's detail so the
// page can tell "curator off" (404), validation (422) and conflicts (409) apart.
export class CuratorApiError extends Error {
  status: number;
  details: string[];

  constructor(status: number, details: string[]) {
    super(details[0] ?? `Request failed with status ${status}.`);
    this.name = 'CuratorApiError';
    this.status = status;
    this.details = details;
  }
}

// The backend answers 409 with this wording when the file on disk no longer
// has the content hash the page opened; other 409s are approval conflicts.
export function isEntryChangedError(error: unknown) {
  return (
    error instanceof CuratorApiError &&
    error.status === 409 &&
    error.details.some((detail) => detail.includes('changed on disk'))
  );
}

function isValidationError(item: unknown): item is ValidationError {
  return typeof item === 'object' && item !== null && 'msg' in item;
}

// FastAPI answers with a string detail (HTTPException) or a list of
// validation errors; both become one line per problem.
function describeDetail(detail: unknown): string[] {
  if (typeof detail === 'string') {
    return [detail];
  }

  if (!Array.isArray(detail)) {
    return [];
  }

  return detail.map((item) => {
    if (typeof item === 'string') {
      return item;
    }

    if (isValidationError(item)) {
      const where = item.loc.filter((part) => part !== 'body').join('.');
      return where ? `${where}: ${item.msg}` : item.msg;
    }

    return JSON.stringify(item);
  });
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(`${CURATOR_URL}${path}`, { ...init, signal });

  if (!response.ok) {
    let details: string[] = [];
    try {
      const body = (await response.json()) as { detail?: unknown };
      details = describeDetail(body.detail);
    } catch {
      details = [];
    }
    throw new CuratorApiError(response.status, details);
  }

  return response.json() as Promise<T>;
}

function jsonInit(method: 'PUT' | 'POST', body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

function entryPath(location: EntryLocation, traitId: string) {
  return `/entries/${location}/${encodeURIComponent(traitId)}`;
}

function entryQuery(location: EntryLocation, method?: CatalogName | null) {
  return location === 'drafts' && method ? `?method=${method}` : '';
}

export function fetchCuratorStatus(signal?: AbortSignal) {
  return request<CuratorStatus>('/status', {}, signal);
}

export function fetchCuratorEntries(signal?: AbortSignal) {
  return request<EntrySummary[]>('/entries', {}, signal);
}

export function fetchCuratorEntry(
  location: EntryLocation,
  traitId: string,
  method?: CatalogName | null,
  signal?: AbortSignal,
) {
  return request<EntryDetail>(
    entryPath(location, traitId) + entryQuery(location, method),
    {},
    signal,
  );
}

export function saveCuratorEntry(
  location: EntryLocation,
  traitId: string,
  entry: TraitEntry,
  // The content_sha256 of the version the page opened; the backend refuses
  // the save (409) when the file on disk has changed since.
  expectedSha256: string,
  method?: CatalogName | null,
  signal?: AbortSignal,
) {
  const body: SaveEntryRequest = { entry, expected_sha256: expectedSha256 };
  return request<EntryDetail>(
    entryPath(location, traitId) + entryQuery(location, method),
    jsonInit('PUT', body),
    signal,
  );
}

export function approveCuratorEntry(
  location: EntryLocation,
  traitId: string,
  body: ApproveRequest,
  method?: CatalogName | null,
  signal?: AbortSignal,
) {
  return request<ApproveResponse>(
    `${entryPath(location, traitId)}/approve${entryQuery(location, method)}`,
    jsonInit('POST', body),
    signal,
  );
}

export function runCuratorResearch(
  body: ResearchRequest,
  signal?: AbortSignal,
) {
  return request<ResearchResponse>('/research', jsonInit('POST', body), signal);
}

// The models of curation/models.json, whether each answers now, and how long
// its drafts took so far.
export function fetchCuratorModels(signal?: AbortSignal) {
  return request<ModelInfo[]>('/models', {}, signal);
}

// The saved runs of one trait, newest first.
export function fetchCuratorRuns(traitId: string, signal?: AbortSignal) {
  return request<RunSummary[]>(
    `/runs?trait_id=${encodeURIComponent(traitId)}`,
    {},
    signal,
  );
}

export function fetchRunDraft(runId: string, signal?: AbortSignal) {
  return request<TraitEntry>(
    `/runs/${encodeURIComponent(runId)}/draft`,
    {},
    signal,
  );
}

// Drafts a saved run again with another model from the same research; the
// trait's draft in the drafts folder is kept.
export function redraftRun(
  runId: string,
  body: RedraftRequest,
  signal?: AbortSignal,
) {
  return request<ResearchResponse>(
    `/runs/${encodeURIComponent(runId)}/redraft`,
    jsonInit('POST', body),
    signal,
  );
}

// Copies a run's draft over the trait's draft in the drafts folder.
// Removes a saved run's folder for good.
export async function deleteRun(runId: string, signal?: AbortSignal) {
  const response = await fetch(
    `${CURATOR_URL}/runs/${encodeURIComponent(runId)}`,
    { method: 'DELETE', signal },
  );
  if (!response.ok) {
    let details: string[] = [];
    try {
      details = describeDetail(
        ((await response.json()) as { detail?: unknown }).detail,
      );
    } catch {
      details = [];
    }
    throw new CuratorApiError(response.status, details);
  }
}

export function adoptRunDraft(runId: string, signal?: AbortSignal) {
  return request<EntrySummary>(
    `/runs/${encodeURIComponent(runId)}/use`,
    { method: 'POST' },
    signal,
  );
}

// dbSNP's gene and alleles of one rsID, and the pair each letter gives.
export function fetchRefSnp(rsid: string, signal?: AbortSignal) {
  return request<RefSnpInfo>(`/refsnp/${encodeURIComponent(rsid)}`, {}, signal);
}

export function fetchCuratorSeeds(signal?: AbortSignal) {
  return request<Seed[]>('/seeds', {}, signal);
}

// Runs the searches for the form's seed and returns suggestions; the backend
// saves nothing but a run folder.
export function discoverCuratorSeed(
  body: DiscoverRequest,
  signal?: AbortSignal,
) {
  return request<DiscoverResponse>('/discover', jsonInit('POST', body), signal);
}

export function saveCuratorSeed(body: SaveSeedRequest, signal?: AbortSignal) {
  return request<Seed>(
    `/seeds/${encodeURIComponent(body.seed.trait_id)}`,
    jsonInit('PUT', body),
    signal,
  );
}

// A new, empty manual draft (409 when the trait already has a draft).
export function createManualDraft(body: NewDraftRequest, signal?: AbortSignal) {
  return request<EntryDetail>(
    '/entries/drafts',
    jsonInit('POST', body),
    signal,
  );
}

// Saves a manual entry in its editable form; a manual draft may be half-written.
export function saveManualDraft(
  location: EntryLocation,
  traitId: string,
  draft: DraftEntry,
  expectedSha256: string,
  method?: CatalogName | null,
  signal?: AbortSignal,
) {
  const body: SaveEntryRequest = { draft, expected_sha256: expectedSha256 };
  return request<EntryDetail>(
    entryPath(location, traitId) + entryQuery(location, method),
    jsonInit('PUT', body),
    signal,
  );
}

// Deletes a draft file for good; refused (409) when it changed since opened.
export async function deleteDraft(
  traitId: string,
  expectedSha256: string,
  method?: CatalogName | null,
  signal?: AbortSignal,
) {
  const query = `expected_sha256=${encodeURIComponent(expectedSha256)}${method ? `&method=${method}` : ''}`;
  const response = await fetch(
    `${CURATOR_URL}${entryPath('drafts', traitId)}?${query}`,
    { method: 'DELETE', signal },
  );
  if (!response.ok) {
    let details: string[] = [];
    try {
      details = describeDetail(
        ((await response.json()) as { detail?: unknown }).detail,
      );
    } catch {
      details = [];
    }
    throw new CuratorApiError(response.status, details);
  }
}

// Copies a complete manual draft to thesis/first-pass/manual, once.
export function takeFirstPass(traitId: string, signal?: AbortSignal) {
  return request<FirstPassResponse>(
    `${entryPath('drafts', traitId)}/first-pass`,
    { method: 'POST' },
    signal,
  );
}

// The public pages of an entry as the editor holds it, saved or not.
export function previewEntry(body: PreviewRequest, signal?: AbortSignal) {
  return request<PreviewResponse>('/preview', jsonInit('POST', body), signal);
}

// The runs going on in the API now.
export function fetchActiveRuns(signal?: AbortSignal) {
  return request<ActiveRunInfo[]>('/runs/active', {}, signal);
}

// A run's full record: steps, checks and warnings (live while it runs).
export function fetchRun(runId: string, signal?: AbortSignal) {
  return request<RunRecord>(`/runs/${encodeURIComponent(runId)}`, {}, signal);
}

// Stops a run at its next check point; it then writes no draft.
export function cancelRun(runId: string, signal?: AbortSignal) {
  return request<ActiveRunInfo>(
    `/runs/${encodeURIComponent(runId)}/cancel`,
    { method: 'POST' },
    signal,
  );
}
