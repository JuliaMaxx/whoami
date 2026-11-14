import { API_BASE_URL } from '../config/env';
import type {
  CatalogName,
  RsidCatalogItem,
  RsidDetail,
  SearchResponse,
  TraitAnalysisDetail,
  TraitAnalysisSummary,
  TraitCatalogDetail,
  TraitCatalogSummary,
} from '../types/api';

function withCatalog(
  path: string,
  catalog: CatalogName,
  extra?: Record<string, string>,
) {
  const params = new URLSearchParams({ ...extra, catalog });
  return `${API_BASE_URL}${path}?${params.toString()}`;
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });

  if (!response.ok) {
    throw new Error(`Request failed with status ${response.status}.`);
  }

  return response.json() as Promise<T>;
}

async function postFile<T>(
  url: string,
  file: File,
  signal?: AbortSignal,
): Promise<T> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(url, {
    method: 'POST',
    body: formData,
    signal,
  });

  if (!response.ok) {
    let detail = '';
    try {
      detail = ((await response.json()) as { detail?: string }).detail ?? '';
    } catch {
      detail = '';
    }
    throw new Error(detail || `Request failed with status ${response.status}.`);
  }

  return response.json() as Promise<T>;
}

export function analyzeDnaFile(
  file: File,
  catalog: CatalogName,
  signal?: AbortSignal,
) {
  return postFile<TraitAnalysisSummary[]>(
    withCatalog('/analyze/', catalog),
    file,
    signal,
  );
}

export function evaluateTrait(
  traitId: string,
  file: File,
  catalog: CatalogName,
  signal?: AbortSignal,
) {
  return postFile<TraitAnalysisDetail>(
    withCatalog(`/traits/${traitId}/evaluate`, catalog),
    file,
    signal,
  );
}

export function fetchTraitCatalog(catalog: CatalogName, signal?: AbortSignal) {
  return getJson<TraitCatalogSummary[]>(
    withCatalog('/traits/', catalog),
    signal,
  );
}

export function fetchTraitDetail(
  traitId: string,
  catalog: CatalogName,
  signal?: AbortSignal,
) {
  return getJson<TraitCatalogDetail>(
    withCatalog(`/traits/${traitId}`, catalog),
    signal,
  );
}

export function fetchRsidCatalog(catalog: CatalogName, signal?: AbortSignal) {
  return getJson<RsidCatalogItem[]>(withCatalog('/rsids/', catalog), signal);
}

export function fetchRsidDetail(
  rsid: string,
  catalog: CatalogName,
  signal?: AbortSignal,
) {
  return getJson<RsidDetail>(withCatalog(`/rsids/${rsid}`, catalog), signal);
}

export function searchCatalog(
  query: string,
  catalog: CatalogName,
  signal?: AbortSignal,
) {
  return getJson<SearchResponse>(
    withCatalog('/search/', catalog, { q: query }),
    signal,
  );
}
