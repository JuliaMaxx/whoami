import type { ModelInfo } from '../types/api';

// The value of the "no model" choice: the template drafter writes the text.
export const TEMPLATE_ONLY = '';

// The id of the default model when it can be used, else the first that can,
// else TEMPLATE_ONLY. Null while the list is not loaded: a run then drafts
// with the backend's default model.
export function firstUsableModel(models: ModelInfo[]): string | null {
  if (models.length === 0) {
    return null;
  }
  const usable = models.filter((model) => model.available);
  return (usable.find((model) => model.default) ?? usable[0])?.id ?? '';
}
