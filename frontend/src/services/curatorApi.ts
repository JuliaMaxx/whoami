import { API_BASE_URL } from '../config/env';
import type {
  ApproveRequest,
  ApproveResponse,
  CuratorStatus,
  EntryDetail,
  EntryLocation,
  EntrySummary,
  ResearchRequest,
  ResearchResponse,
  SaveEntryRequest,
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

export function fetchCuratorStatus(signal?: AbortSignal) {
  return request<CuratorStatus>('/status', {}, signal);
}

export function fetchCuratorEntries(signal?: AbortSignal) {
  return request<EntrySummary[]>('/entries', {}, signal);
}

export function fetchCuratorEntry(
  location: EntryLocation,
  traitId: string,
  signal?: AbortSignal,
) {
  return request<EntryDetail>(entryPath(location, traitId), {}, signal);
}

export function saveCuratorEntry(
  location: EntryLocation,
  traitId: string,
  entry: TraitEntry,
  // The content_sha256 of the version the page opened; the backend refuses
  // the save (409) when the file on disk has changed since.
  expectedSha256: string,
  signal?: AbortSignal,
) {
  const body: SaveEntryRequest = { entry, expected_sha256: expectedSha256 };
  return request<EntryDetail>(
    entryPath(location, traitId),
    jsonInit('PUT', body),
    signal,
  );
}

export function approveCuratorEntry(
  location: EntryLocation,
  traitId: string,
  body: ApproveRequest,
  signal?: AbortSignal,
) {
  return request<ApproveResponse>(
    `${entryPath(location, traitId)}/approve`,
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
