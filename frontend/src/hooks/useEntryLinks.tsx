import { useCallback, useContext, useMemo, useState } from 'react';

import LinkPopup, { type NewPlace } from '../components/curator/LinkPopup';
import {
  EvidenceJumpContext,
  type FieldLinks,
} from '../context/FieldLinksContext';
import {
  type EntryLike,
  fieldGroups,
  nextId,
  withMarkerFinding,
} from '../utils/entryFields';

type SourceLike = { id: string; name: string; url?: string | null };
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

  const showEvidence = useContext(EvidenceJumpContext);

  // A source by its name, a place in it as "source name · where".
  const nameOf = useCallback(
    (id: string) => {
      const finding = findings.find((item) => item.id === id);
      if (finding) {
        const source = sources.find((item) => item.id === finding.source_id);
        return `${source?.name || finding.source_id} · ${finding.locator}`;
      }
      const source = sources.find((item) => item.id === id);
      return source ? source.name || `${id} (no name yet)` : id;
    },
    [findings, sources],
  );

  // The source an id belongs to: itself, or the source of its place.
  const sourceOf = useCallback(
    (id: string) => findings.find((item) => item.id === id)?.source_id ?? id,
    [findings],
  );

  const urlOf = useCallback(
    (id: string) =>
      sources.find((item) => item.id === sourceOf(id))?.url ?? null,
    [sources, sourceOf],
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
      nameOf,
      sourceOf,
      open: (path, label) => setTarget({ path, label }),
    };
  }, [entry, nameOf, sourceOf]);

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

  function add(path: string, added: string[]) {
    setLinks(path, (ids) => [
      ...ids,
      ...added.filter((id) => !ids.includes(id)),
    ]);
    for (const id of added) {
      onChange((current) => withMarkerFinding(current, path, id));
    }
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

  // The field's own links first, then what its part rests on.
  const linkedOf = (path: string) => {
    const own = entry?.citations?.[path] ?? [];
    const inherited = (context?.restsOn(path) ?? []).filter(
      (id) => !own.includes(id),
    );
    return [
      ...own.map((id) => ({ id, inherited: false })),
      ...inherited.map((id) => ({ id, inherited: true })),
    ].map((item) => ({
      ...item,
      name: nameOf(item.id),
      detail: findings.find((finding) => finding.id === item.id)?.statement,
      url: urlOf(item.id),
    }));
  };

  const popup =
    entry && target ? (
      <LinkPopup
        label={target.label}
        path={target.path}
        linked={linkedOf(target.path)}
        sources={sources.map((source) => ({
          id: source.id,
          name: nameOf(source.id),
          url: source.url ?? null,
          places: findings
            .filter((finding) => finding.source_id === source.id)
            .map((finding) => ({
              id: finding.id,
              name: nameOf(finding.id),
              detail: finding.statement,
              url: source.url ?? null,
            })),
        }))}
        onUnlink={(id) =>
          setLinks(target.path, (ids) => ids.filter((item) => item !== id))
        }
        onLink={(ids) => add(target.path, ids)}
        onLinkPlace={(place) => addPlace(target.path, place)}
        onClose={() => setTarget(null)}
        onShowEvidence={
          showEvidence
            ? (id) => {
                setTarget(null);
                showEvidence(id);
              }
            : undefined
        }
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

  return { context, popup, nameOf, urlOf };
}

export default useEntryLinks;
