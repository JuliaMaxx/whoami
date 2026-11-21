import type {
  CatalogName,
  EvidenceLevel,
  MarkerRole,
  MarkerStatus,
} from '../types/api';

// "moderate" -> "Moderate": a stored value shown as a label.
export function capitalize(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatEvidenceLabel(level: EvidenceLevel) {
  return capitalize(level);
}

export function formatCatalogLabel(catalog: CatalogName) {
  return catalog === 'manual' ? 'Manual' : 'Pipeline';
}

const statusLabels: Record<MarkerStatus, string> = {
  found: 'Found',
  missing: 'Missing',
  no_call: 'No call',
  partial: 'Partial call',
  conflicting: 'Conflicting',
  unsupported: 'Unsupported',
  build_mismatch: 'Build mismatch',
};

export function formatStatusLabel(status: MarkerStatus) {
  return statusLabels[status];
}

export function formatRoleLabel(role: MarkerRole) {
  return role === 'primary' ? 'Primary' : 'Context';
}

export function formatMarkersFound(found: number, total: number) {
  return `${found} of ${total}`;
}
