import { useContext, useState } from 'react';

import { SavedVersionContext } from '../context/FieldLinksContext';

// The saved value of a part of the editor (a field, a section, a whole
// group): what it held when the entry was last loaded or saved. Each save
// changes SavedVersionContext, and the part's value at that moment becomes
// its saved value.
export function useSaved<T>(value: T): T {
  const version = useContext(SavedVersionContext);
  const [saved, setSaved] = useState({ version, value });
  if (saved.version !== version) {
    setSaved({ version, value });
  }
  return saved.value;
}

export function sameValue(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// React keys for a list the curator reorders: a moved item keeps its key,
// so its fields keep their saved values and only the list shows a change.
// When the list's length changes from outside (a reset, a reload), keys are
// added or dropped at the end.
export function useListKeys(count: number) {
  // The keys, and the number the next new key takes.
  const [list, setList] = useState(() => ({
    keys: Array.from({ length: count }, (_, n) => `k${n}`),
    next: count,
  }));
  let shown = list;
  if (list.keys.length !== count) {
    const added = Math.max(0, count - list.keys.length);
    shown = {
      keys:
        added > 0
          ? [
              ...list.keys,
              ...Array.from({ length: added }, (_, n) => `k${list.next + n}`),
            ]
          : list.keys.slice(0, count),
      next: list.next + added,
    };
    setList(shown);
  }
  return {
    keys: shown.keys,
    // The same order change as the list: order[i] is the old position of
    // the item now at i (removals leave positions out).
    reorder: (order: number[]) =>
      setList((current) => ({
        ...current,
        keys: order.map((old) => current.keys[old]),
      })),
  };
}
