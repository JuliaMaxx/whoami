import { createContext, useContext } from 'react';

// What a field's 🔗 button needs from the editor around it: the ids linked
// to a path, the findings its part rests on (a section's, a marker's or a
// result's own list, which cover every field of it), a short name for an id,
// and opening the link popup.
export type FieldLinks = {
  linksOf: (path: string) => string[];
  restsOn: (path: string) => string[];
  nameOf: (id: string) => string;
  open: (path: string, label: string) => void;
};

export const FieldLinksContext = createContext<FieldLinks | null>(null);

export function useFieldLinks() {
  return useContext(FieldLinksContext);
}
