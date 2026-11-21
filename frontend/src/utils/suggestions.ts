import type { Seed, Suggestion } from '../types/api';

// One key per suggestion: an allele name is per marker.
export function suggestionKey(suggestion: Suggestion) {
  return `${suggestion.kind}:${suggestion.rsid ?? ''}:${suggestion.value}`;
}

// "Caffeine Processing Speed" -> "caffeine_processing_speed", like the backend.
export function slugify(name: string) {
  return (
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '') || 'trait'
  );
}

// A comma- or line-separated field as a clean list.
export function splitList(text: string) {
  return text
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function emptySeed(): Seed {
  return { trait_id: '', name: '', category: 'health' };
}
