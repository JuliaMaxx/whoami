import { useCallback, useContext, useMemo, useState } from 'react';

import LinkPopup from '../components/curator/LinkPopup';
import {
  EvidenceJumpContext,
  type FieldLinks,
  type GroupTarget,
} from '../context/FieldLinksContext';
import {
  type EntryLike,
  fieldGroups,
  isOwnPlace,
  nextId,
  type PlaceInput,
  withMarkerFinding,
  withoutFinding,
  withPlace,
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

type Target = { kind: 'field'; path: string; label: string } | GroupTarget;

// The links of an entry: each field's own (its `citations` block) and each
// part's (a section's, result's or marker's `finding_ids`), what their 🔗
// buttons show, and the one popup that changes them. A new place in a
// source becomes a finding ("F3") in the entry's evidence, so it also shows
// in the Evidence tab and, when it supports or contradicts, in the public
// note; the curator can change or delete it later.
function useEntryLinks<E extends LinkableEntry>(
  entry: E | null,
  onChange: (update: (current: E) => E) => void,
  // Where the curator adds a source (a manual draft's Sources group): the
  // popup offers the way there when the entry has none.
  onNeedSource?: () => void,
) {
  const [target, setTarget] = useState<Target | null>(null);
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
      open: (path, label) => setTarget({ kind: 'field', path, label }),
      openGroup: (group) => setTarget(group),
    };
  }, [entry, nameOf, sourceOf]);

  function saveField(path: string, ids: string[]) {
    onChange((current) => {
      const citations = { ...(current.citations ?? {}) };
      if (ids.length > 0) {
        citations[path] = ids;
      } else {
        delete citations[path];
      }
      let next = { ...current, citations };
      for (const id of ids) {
        next = withMarkerFinding(next, path, id);
      }
      return next;
    });
  }

  function addPlace(place: PlaceInput) {
    const taken = [
      ...sources.map((source) => source.id),
      ...findings.map((finding) => finding.id),
    ];
    const id = nextId('F', taken);
    onChange((current) => withPlace(current, id, place));
    return id;
  }

  function placeOf(id: string): PlaceInput | null {
    const finding = findings.find((item) => item.id === id);
    return finding
      ? {
          source_id: finding.source_id,
          locator: finding.locator,
          statement: finding.statement,
          support: finding.support as PlaceInput['support'],
          quote: finding.quote ?? '',
        }
      : null;
  }

  const choices = sources.map((source) => ({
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
        own: isOwnPlace(finding.id),
      })),
  }));

  const inherited =
    target?.kind === 'field'
      ? (context?.restsOn(target.path) ?? []).map((id) => ({
          id,
          name: nameOf(id),
          detail: findings.find((finding) => finding.id === id)?.statement,
          url: urlOf(id),
        }))
      : [];

  const popup =
    entry && target ? (
      <LinkPopup
        // A new target starts with its own ticks.
        key={target.kind === 'field' ? target.path : `group:${target.label}`}
        title={
          target.kind === 'field'
            ? `Sources of “${target.label}”`
            : `Sources of ${target.label}`
        }
        path={target.kind === 'field' ? target.path : undefined}
        group={target.kind === 'group'}
        required={target.kind === 'group' && target.required}
        initial={
          target.kind === 'field'
            ? (entry.citations?.[target.path] ?? [])
            : target.ids
        }
        inherited={inherited}
        sources={choices}
        onSave={(ids) =>
          target.kind === 'field'
            ? saveField(target.path, ids)
            : target.onSave(ids)
        }
        onAddPlace={addPlace}
        onEditPlace={(id, place) =>
          onChange((current) => withPlace(current, id, place))
        }
        onDeletePlace={(id) =>
          onChange((current) => withoutFinding(current, id))
        }
        placeOf={placeOf}
        onShowEvidence={showEvidence ?? undefined}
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

  return { context, popup, nameOf, urlOf };
}

export default useEntryLinks;
