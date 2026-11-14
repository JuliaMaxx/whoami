import type { CatalogName } from '../types/api';

const DEFAULT_API_URL = 'http://127.0.0.1:8000';

export const API_BASE_URL = import.meta.env.VITE_API_URL ?? DEFAULT_API_URL;

// The pipeline catalog is the product; the manual catalog is the comparison.
export const DEFAULT_CATALOG: CatalogName =
  import.meta.env.VITE_DEFAULT_CATALOG === 'manual' ? 'manual' : 'pipeline';
