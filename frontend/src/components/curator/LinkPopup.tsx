import { useEffect, useId, useRef, useState } from 'react';

import { useConfirm } from '../../context/ConfirmContext';
import type { PlaceInput } from '../../utils/entryFields';
import Button from '../Button';
import { PlaceForm } from './PlaceForm';

// One source or one place in it (a finding), named the way a reader knows
// it: "Cornelis et al. 2006 · Abstract".
export type LinkChoice = {
  id: string;
  name: string;
  // What the place says, shown under its name.
  detail?: string;
  url?: string | null;
  // A place the curator wrote: it can be changed and deleted.
  own?: boolean;
};

// A source with the places in it that the entry records.
export type SourceChoice = LinkChoice & { places: LinkChoice[] };

type Props = {
  title: string;
  // The field path, e.g. "markers.rs671.genotypes.AG.meaning"; absent for
  // a whole section, result or marker.
  path?: string;
  // A whole section, result or marker: its list holds places only.
  group?: boolean;
  // At least one link is needed (a marker).
  required?: boolean;
  // Linked now, by this field or part itself.
  initial: string[];
  // Field only: what its section, result or marker is linked to; they count
  // for the field and are changed with the part's own 🔗.
  inherited: LinkChoice[];
  sources: SourceChoice[];
  // The new list of links.
  onSave: (ids: string[]) => void;
  // Records a new place and returns its id.
  onAddPlace: (place: PlaceInput) => string;
  onEditPlace: (id: string, place: PlaceInput) => void;
  // Removes a place the curator wrote, with every link to it.
  onDeletePlace: (id: string) => void;
  placeOf: (id: string) => PlaceInput | null;
  // Shows one source or place over the page.
  onShowEvidence?: (id: string) => void;
  onClose: () => void;
  // A manual draft with no source yet: takes the curator to its Sources.
  onAddSource?: () => void;
};

// The ↗ to the source itself and "Evidence" for the place as recorded.
function OpenLinks({
  item,
  onShowEvidence,
}: {
  item: LinkChoice;
  onShowEvidence?: (id: string) => void;
}) {
  return (
    <>
      {item.url ? (
        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          className="ui-link shrink-0 text-xs"
          title="Open the source"
          aria-label={`Open ${item.name}`}
        >
          ↗
        </a>
      ) : null}
      {onShowEvidence ? (
        <button
          type="button"
          className="ui-link shrink-0 text-xs"
          title="Read what is recorded"
          aria-label={`Show ${item.name}`}
          onClick={() => onShowEvidence(item.id)}
        >
          Evidence
        </button>
      ) : null}
    </>
  );
}

// The sources of one field or one whole part: tick and untick sources and
// places in them, record a new place, change or delete a place you wrote.
// Nothing changes until "Save links".
function LinkPopup({
  title,
  path,
  group = false,
  required = false,
  initial,
  inherited,
  sources,
  onSave,
  onAddPlace,
  onEditPlace,
  onDeletePlace,
  placeOf,
  onShowEvidence,
  onClose,
  onAddSource,
}: Props) {
  const ids = useId();
  const ask = useConfirm();
  const [selected, setSelected] = useState<string[]>(initial);
  // 'pick': the list; 'new': a new place; else the id of a place to change.
  const [mode, setMode] = useState<string>('pick');
  const [query, setQuery] = useState('');
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });

  // Focus moves into the dialog once, Tab stays inside it, and on close
  // focus goes back to the 🔗 button that opened it.
  useEffect(() => {
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    dialogRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      const dialog = dialogRef.current;
      if (event.key === 'Escape') {
        closeRef.current();
      } else if (event.key === 'Tab' && dialog) {
        const focusable = Array.from(
          dialog.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), input:not([disabled]), textarea, [tabindex="0"]',
          ),
        );
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const active = document.activeElement;
        if (event.shiftKey && (active === first || active === dialog)) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      opener?.focus({ preventScroll: true });
    };
  }, []);

  const changed =
    selected.length !== initial.length ||
    selected.some((id) => !initial.includes(id));
  const inheritedIds = inherited.map((item) => item.id);
  const byId = new Map(
    sources.flatMap((source) => [
      [source.id, source] as const,
      ...source.places.map((place) => [place.id, place] as const),
    ]),
  );

  function toggle(id: string) {
    setSelected((current) =>
      current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id],
    );
  }

  async function remove(item: LinkChoice) {
    const yes = await ask({
      title: 'Delete this place?',
      message: `${item.name}: it is removed from the evidence with every link to it, in every field.`,
      confirmLabel: 'Delete place',
      danger: true,
    });
    if (yes) {
      onDeletePlace(item.id);
      setSelected((current) => current.filter((other) => other !== item.id));
    }
  }

  const needle = query.trim().toLowerCase();
  const matches = (item: LinkChoice) =>
    !needle ||
    `${item.id} ${item.name} ${item.detail ?? ''}`
      .toLowerCase()
      .includes(needle);
  const shownSources = sources
    .map((source) => ({
      ...source,
      places: matches(source) ? source.places : source.places.filter(matches),
    }))
    .filter((source) => matches(source) || source.places.length > 0);

  const option = (item: LinkChoice, nested: boolean) => {
    const fromPart = !group && inheritedIds.includes(item.id);
    // A whole section's list holds places only.
    const wholeSourceOff = group && !nested;
    const checked = fromPart || selected.includes(item.id);
    return (
      <li
        key={item.id}
        className={`flex min-w-0 items-start gap-2xs ${nested ? 'pl-lg' : ''}`}
      >
        <label
          className={`flex min-w-0 flex-1 items-start gap-2xs text-sm ${wholeSourceOff ? '' : 'cursor-pointer'}`}
        >
          {wholeSourceOff ? (
            <span className="w-[1.1rem] shrink-0" aria-hidden="true" />
          ) : (
            <input
              type="checkbox"
              className="ui-checkbox mt-[0.2rem] shrink-0"
              checked={checked}
              disabled={fromPart}
              onChange={() => toggle(item.id)}
            />
          )}
          <span className="min-w-0">
            <span
              className={`block wrap-anywhere ${nested ? 'text-content-subtle' : 'font-semibold text-content'}`}
            >
              {nested
                ? item.name.split(' · ').slice(1).join(' · ') || item.name
                : item.name}
              {fromPart ? (
                <span className="text-content-faint">
                  {' '}
                  · linked for the whole part
                </span>
              ) : null}
            </span>
            {item.detail ? (
              <span className="ui-detail-note block wrap-anywhere">
                {item.detail}
              </span>
            ) : null}
          </span>
        </label>
        <OpenLinks item={item} onShowEvidence={onShowEvidence} />
        {item.own ? (
          <>
            <button
              type="button"
              className="ui-link shrink-0 text-xs"
              aria-label={`Change ${item.name}`}
              title="Change this place"
              onClick={() => setMode(item.id)}
            >
              ✎
            </button>
            <button
              type="button"
              className="ui-link shrink-0 text-xs"
              aria-label={`Delete ${item.name}`}
              title="Delete this place"
              onClick={() => void remove(item)}
            >
              🗑
            </button>
          </>
        ) : null}
      </li>
    );
  };

  const linkedRows = [
    ...selected.map((id) => ({ id, fromPart: false })),
    ...(group
      ? []
      : inheritedIds
          .filter((id) => !selected.includes(id))
          .map((id) => ({ id, fromPart: true }))),
  ];
  const editing = mode !== 'pick' && mode !== 'new' ? placeOf(mode) : null;

  return (
    <div
      className="ui-modal-backdrop"
      onPointerDown={(event) => {
        // A stray tap outside never throws away unsaved ticks.
        if (
          event.target === event.currentTarget &&
          !changed &&
          mode === 'pick'
        ) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        tabIndex={-1}
        className="ui-search-modal mt-0 max-h-[calc(100vh-4rem)] overflow-y-auto outline-none"
      >
        <h2 id={`${ids}-title`} className="text-lg font-semibold text-content">
          {title}
        </h2>
        {path ? (
          <p className="ui-detail-note font-mono wrap-anywhere">{path}</p>
        ) : (
          <p className="ui-detail-note">
            A place linked here supports every text of this part.
          </p>
        )}

        <div className="mt-sm grid gap-2xs">
          <span className="ui-detail-note">
            Linked{required ? ' (at least one)' : ''}:
          </span>
          {linkedRows.length === 0 ? (
            <span
              className={`ui-detail-note ${required ? 'text-warning-content' : ''}`}
            >
              nothing yet
            </span>
          ) : (
            <ul className="grid gap-2xs">
              {linkedRows.map(({ id, fromPart }) => {
                const item = byId.get(id) ??
                  inherited.find((other) => other.id === id) ?? {
                    id,
                    name: id,
                  };
                return (
                  <li
                    key={id}
                    className="ui-panel-subtle flex min-w-0 items-start gap-2xs py-2xs"
                  >
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="block text-content wrap-anywhere">
                        {item.name}
                      </span>
                      {fromPart ? (
                        <span className="ui-detail-note block">
                          linked for the whole part this field belongs to
                        </span>
                      ) : null}
                    </span>
                    <OpenLinks item={item} onShowEvidence={onShowEvidence} />
                    {!fromPart ? (
                      <button
                        type="button"
                        className="shrink-0 text-content-faint hover:text-content"
                        aria-label={`Unlink ${item.name}`}
                        onClick={() => toggle(id)}
                      >
                        ×
                      </button>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {sources.length === 0 ? (
          <div className="ui-panel-subtle mt-md flex flex-wrap items-center justify-between gap-sm text-sm">
            <p>Add a source first (in Sources); then link fields to it.</p>
            {onAddSource ? (
              <Button variant="secondary" onClick={onAddSource}>
                Go to Sources
              </Button>
            ) : null}
          </div>
        ) : mode === 'pick' ? (
          <div className="mt-md grid gap-sm">
            <div className="flex flex-wrap items-center gap-sm">
              <input
                type="search"
                className="ui-search-input min-w-0 flex-1 font-normal"
                placeholder="Search sources and places"
                aria-label="Search sources and places"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <Button variant="secondary" onClick={() => setMode('new')}>
                + New place in a source
              </Button>
            </div>
            <ul className="ui-scroll-area grid max-h-[40vh] gap-xs rounded-sm border border-border p-sm">
              {shownSources.length === 0 ? (
                <li className="ui-detail-note">Nothing matches.</li>
              ) : (
                shownSources.map((source) => (
                  <li key={source.id} className="grid gap-3xs">
                    <ul className="grid gap-3xs">
                      {option(source, false)}
                      {source.places.map((item) => option(item, true))}
                    </ul>
                  </li>
                ))
              )}
            </ul>
            <p className="ui-detail-note">
              {group
                ? 'Tick the places in sources this whole part rests on.'
                : 'Tick a whole source or a place in it; untick to unlink.'}{' '}
              Places you wrote (✎) can be changed or deleted.
            </p>
          </div>
        ) : (
          <div className="mt-md grid gap-2xs">
            <p className="ui-detail-note">
              {editing
                ? 'Change the place: every field linked to it follows.'
                : 'A new place in a source: it is recorded, ticked here and listed in the Evidence tab.'}
            </p>
            <PlaceForm
              key={mode}
              sources={sources.map((source) => ({
                id: source.id,
                name: source.name,
              }))}
              initial={editing ?? undefined}
              saveLabel={editing ? 'Save the place' : 'Add and tick it'}
              onCancel={() => setMode('pick')}
              onSave={(place) => {
                if (editing) {
                  onEditPlace(mode, place);
                } else {
                  const id = onAddPlace(place);
                  setSelected((current) => [...current, id]);
                }
                setMode('pick');
              }}
            />
          </div>
        )}

        {mode === 'pick' ? (
          <div className="mt-lg flex flex-wrap justify-end gap-sm">
            <Button variant="secondary" onClick={onClose}>
              {changed ? 'Cancel' : 'Close'}
            </Button>
            <Button
              disabled={!changed}
              onClick={() => {
                onSave(selected);
                onClose();
              }}
            >
              Save links
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default LinkPopup;
