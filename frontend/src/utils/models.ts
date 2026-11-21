import type { ModelInfo } from '../types/api';

// The value of the "no model" choice: the template drafter writes the text.
export const TEMPLATE_ONLY = '';

// The model's name as the list gives it ("Qwen 2.5 7B (local)"). A run names
// its model by id or by the provider's name for it; an unknown one shows as
// it is, and no model at all as null.
export function modelLabel(
  models: ModelInfo[],
  id: string | null | undefined,
): string | null {
  if (!id) {
    return null;
  }
  return (
    models.find((model) => model.id === id || model.model === id)?.label ?? id
  );
}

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
