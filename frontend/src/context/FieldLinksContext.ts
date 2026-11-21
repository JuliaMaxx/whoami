import { createContext, useContext } from 'react';

// What a field's 🔗 button needs from the editor around it: the ids linked
// to a path, the findings its part rests on (a section's, a marker's or a
// result's own list, which cover every field of it), a short name for an id,
// and opening the link popup.
export type FieldLinks = {
  linksOf: (path: string) => string[];
  restsOn: (path: string) => string[];
  nameOf: (id: string) => string;
  // The source an id is or belongs to (a finding's source).
  sourceOf: (id: string) => string;
  open: (path: string, label: string) => void;
};

export const FieldLinksContext = createContext<FieldLinks | null>(null);

export function useFieldLinks() {
  return useContext(FieldLinksContext);
}

// Changes whenever the editor's entry is saved (the saved file's hash): a
// field remembers its value at that moment and offers to put it back.
export const SavedVersionContext = createContext('');

// Opens the Evidence tab at one source or finding (by id).
export const EvidenceJumpContext = createContext<((id: string) => void) | null>(
  null,
);
