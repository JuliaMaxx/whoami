import { useCallback, useMemo, useState } from 'react';

import LinkPopup, { type NewPlace } from '../components/curator/LinkPopup';
import type { FieldLinks } from '../context/FieldLinksContext';
import {
  type EntryLike,
  fieldGroups,
  nextId,
  withMarkerFinding,
} from '../utils/entryFields';

type SourceLike = { id: string; name: string };
type FindingLike = {
  id: string;
  source_id: string;
  locator: string;
  statement: string;
  support: string;
  quote?: string | null;
};

export type LinkableEntry = EntryLike & {
  evidence: { sources: SourceLike[]; findings: FindingLike[] };
};

// The links of an entry's fields (its `citations` block): what each field's
// 🔗 button shows, and the popup that changes them. A new place in a source
// becomes a finding ("F3") in the entry's evidence, so it also shows in the
// Evidence tab and, when it supports or contradicts, in the public note.
function useEntryLinks<E extends LinkableEntry>(
  entry: E | null,
  onChange: (update: (current: E) => E) => void,
  // Where the curator adds a source (a manual draft's Sources group): the
  // popup offers the way there when the entry has none.
  onNeedSource?: () => void,
) {
  const [target, setTarget] = useState<{ path: string; label: string } | null>(
    null,
  );
  const sources = useMemo(() => entry?.evidence.sources ?? [], [entry]);
  const findings = useMemo(() => entry?.evidence.findings ?? [], [entry]);

  const nameOf = useCallback(
    (id: string) => {
      const finding = findings.find((item) => item.id === id);
      return finding ? `${id} ${finding.source_id} · ${finding.locator}` : id;
    },
    [findings],
  );

  const context: FieldLinks | null = useMemo(() => {
    if (!entry) {
      return null;
    }
    // Each path with the findings of its part (section, marker, result).
    const restsOn = new Map<string, string[]>();
    for (const [paths, groupFindings] of fieldGroups(entry)) {
      for (const path of paths) {
        restsOn.set(path, groupFindings);
      }
    }
    return {
      linksOf: (path) => entry.citations?.[path] ?? [],
      restsOn: (path) => restsOn.get(path) ?? [],
      nameOf: (id) => id,
      open: (path, label) => setTarget({ path, label }),
    };
  }, [entry]);

  function setLinks(path: string, change: (ids: string[]) => string[]) {
    onChange((current) => {
      const citations = { ...(current.citations ?? {}) };
      const ids = change(citations[path] ?? []);
      if (ids.length > 0) {
        citations[path] = ids;
      } else {
        delete citations[path];
      }
      return { ...current, citations };
    });
  }

  function add(path: string, id: string) {
    setLinks(path, (ids) => (ids.includes(id) ? ids : [...ids, id]));
    onChange((current) => withMarkerFinding(current, path, id));
  }

  function addPlace(path: string, place: NewPlace) {
    onChange((current) => {
      const taken = [
        ...current.evidence.sources.map((source) => source.id),
        ...current.evidence.findings.map((finding) => finding.id),
      ];
      const id = nextId('F', taken);
      const finding = {
        id,
        source_id: place.source_id,
        locator: place.locator,
        statement: place.statement,
        support: place.support,
        quote: place.quote || null,
      } as E['evidence']['findings'][number];
      const citations = { ...(current.citations ?? {}) };
      citations[path] = [...(citations[path] ?? []), id];
      return withMarkerFinding(
        {
          ...current,
          evidence: {
            ...current.evidence,
            findings: [...current.evidence.findings, finding],
          },
          citations,
        },
        path,
        id,
      );
    });
  }

  const popup =
    entry && target ? (
      <LinkPopup
        label={target.label}
        path={target.path}
        linked={(entry.citations?.[target.path] ?? []).map((id) => ({
          id,
          name: sources.some((source) => source.id === id)
            ? `${id} whole source`
            : nameOf(id),
        }))}
        sources={sources.map((source) => ({
          id: source.id,
          name: `${source.id} ${source.name || '(no name yet)'}`,
        }))}
        findings={findings.map((finding) => ({
          id: finding.id,
          name: nameOf(finding.id),
        }))}
        onUnlink={(id) =>
          setLinks(target.path, (ids) => ids.filter((item) => item !== id))
        }
        onLinkSource={(id) => add(target.path, id)}
        onLinkFinding={(id) => add(target.path, id)}
        onLinkPlace={(place) => addPlace(target.path, place)}
        onClose={() => setTarget(null)}
        onAddSource={
          onNeedSource
            ? () => {
                setTarget(null);
                onNeedSource();
              }
            : undefined
        }
      />
    ) : null;

  return { context, popup, nameOf };
}

export default useEntryLinks;
