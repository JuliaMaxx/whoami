import { useEffect, useId, useRef, useState } from 'react';

import Button from '../Button';
import Dropdown from '../Dropdown';
import TextArea from '../TextArea';

export type Support = 'supports' | 'contradicts' | 'context';

export type NewPlace = {
  source_id: string;
  locator: string;
  quote: string;
  statement: string;
  support: Support;
};

// One source or one place in it (a finding), named the way a reader knows
// it: "Cornelis et al. 2006 · Abstract".
export type LinkChoice = {
  id: string;
  name: string;
  // What the place says, shown under its name.
  detail?: string;
  url?: string | null;
};

// A source with the places in it that the entry already records.
export type SourceChoice = LinkChoice & { places: LinkChoice[] };

export type LinkedItem = LinkChoice & {
  // Covered by the section, marker or result the field belongs to, not
  // linked to the field itself: it cannot be removed here.
  inherited: boolean;
};

type Props = {
  label: string;
  // The field path, e.g. "markers.rs671.genotypes.AG.meaning".
  path: string;
  linked: LinkedItem[];
  sources: SourceChoice[];
  onUnlink: (id: string) => void;
  // Links sources and places already recorded, several at once.
  onLink: (ids: string[]) => void;
  // Creates a finding (a place in a source) and links it.
  onLinkPlace: (place: NewPlace) => void;
  onClose: () => void;
  // Opens the Evidence tab at a source or place.
  onShowEvidence?: (id: string) => void;
  // A manual draft with no source yet: takes the curator to its Sources.
  onAddSource?: () => void;
};

type Mode = 'pick' | 'place';

const supportOptions: { value: Support; label: string }[] = [
  { value: 'context', label: 'Context' },
  { value: 'supports', label: 'Supports' },
  { value: 'contradicts', label: 'Contradicts' },
];

// The ↗ to the source itself and the → to its row in the Evidence tab.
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
          title="Show it in the Evidence tab"
          aria-label={`Show ${item.name} in the Evidence tab`}
          onClick={() => onShowEvidence(item.id)}
        >
          Evidence
        </button>
      ) : null}
    </>
  );
}

// The sources of one field: what it is linked to (its own links and what its
// section, marker or result rests on), ticking more sources or places to
// link at once, or recording a new place in a source (stored as a finding:
// where, an optional verbatim quote, what it says, and whether it supports,
// contradicts or only gives context).
function LinkPopup({
  label,
  path,
  linked,
  sources,
  onUnlink,
  onLink,
  onLinkPlace,
  onClose,
  onShowEvidence,
  onAddSource,
}: Props) {
  const ids = useId();
  const [mode, setMode] = useState<Mode>('pick');
  const [query, setQuery] = useState('');
  const [ticked, setTicked] = useState<string[]>([]);
  const [place, setPlace] = useState<NewPlace>({
    source_id: sources[0]?.id ?? '',
    locator: '',
    quote: '',
    statement: '',
    support: 'context',
  });
  const dialogRef = useRef<HTMLDivElement>(null);
  // The page re-renders while the popup is open (run polling, the preview);
  // the latest onClose is read from here so the effect below runs once.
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

  const ownIds = linked
    .filter((item) => !item.inherited)
    .map((item) => item.id);
  const canPlace = Boolean(
    place.source_id && place.locator.trim() && place.statement.trim(),
  );
  const canLink = mode === 'pick' ? ticked.length > 0 : canPlace;

  // Something is chosen or typed: a stray tap outside does not lose it.
  const typed =
    ticked.length > 0 ||
    Boolean(
      place.locator.trim() || place.quote.trim() || place.statement.trim(),
    );

  function link() {
    if (!canLink) {
      return;
    }
    if (mode === 'pick') {
      onLink(ticked);
    } else {
      onLinkPlace({
        ...place,
        locator: place.locator.trim(),
        quote: place.quote.trim(),
        statement: place.statement.trim(),
      });
    }
    onClose();
  }

  function toggle(id: string) {
    setTicked((current) =>
      current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id],
    );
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
    const already = ownIds.includes(item.id);
    return (
      <li
        key={item.id}
        className={`flex min-w-0 items-start gap-2xs ${nested ? 'pl-lg' : ''}`}
      >
        <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2xs text-sm">
          <input
            type="checkbox"
            className="ui-checkbox mt-[0.2rem] shrink-0"
            checked={already || ticked.includes(item.id)}
            disabled={already}
            onChange={() => toggle(item.id)}
          />
          <span className="min-w-0">
            <span
              className={`block wrap-anywhere ${nested ? 'text-content-subtle' : 'font-semibold text-content'}`}
            >
              {nested
                ? item.name.split(' · ').slice(1).join(' · ') || item.name
                : item.name}
              {already ? (
                <span className="text-content-faint"> · linked</span>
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
      </li>
    );
  };

  return (
    <div
      className="ui-modal-backdrop"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget && !typed) {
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
          Sources of “{label}”
        </h2>
        {/* Which "Meaning" or "Title": the field's place in the entry. */}
        <p className="ui-detail-note font-mono wrap-anywhere">{path}</p>

        <div className="mt-sm grid gap-2xs">
          <span className="ui-detail-note">Linked:</span>
          {linked.length === 0 ? (
            <span className="ui-detail-note">nothing yet</span>
          ) : (
            <ul className="grid gap-2xs">
              {linked.map((item) => (
                <li
                  key={item.id}
                  className="ui-panel-subtle flex min-w-0 items-start gap-2xs py-2xs"
                >
                  <span className="min-w-0 flex-1 text-sm">
                    <span className="block text-content wrap-anywhere">
                      {item.name}
                    </span>
                    {item.inherited ? (
                      <span className="ui-detail-note block">
                        from the part this field belongs to
                      </span>
                    ) : null}
                  </span>
                  <OpenLinks item={item} onShowEvidence={onShowEvidence} />
                  {!item.inherited ? (
                    <button
                      type="button"
                      className="shrink-0 text-content-faint hover:text-content"
                      aria-label={`Remove the link to ${item.name}`}
                      onClick={() => onUnlink(item.id)}
                    >
                      ×
                    </button>
                  ) : null}
                </li>
              ))}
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
        ) : (
          <div className="mt-md grid gap-sm">
            <div
              className="ui-segmented-control w-max max-w-full"
              role="tablist"
              aria-label="Add"
            >
              {(
                [
                  ['pick', 'Pick sources'],
                  ['place', 'New place in a source'],
                ] as const
              ).map(([value, text]) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={mode === value}
                  onClick={() => setMode(value)}
                  className={`ui-segmented-control-option whitespace-nowrap ${
                    mode === value
                      ? 'ui-segmented-control-option-active'
                      : 'ui-segmented-control-option-inactive'
                  }`}
                >
                  {text}
                </button>
              ))}
            </div>

            {mode === 'pick' ? (
              <>
                <input
                  type="search"
                  className="ui-search-input font-normal"
                  placeholder="Search sources and places"
                  aria-label="Search sources and places"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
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
                  Tick a whole source or a place in it; tick several to link
                  them together.
                </p>
              </>
            ) : (
              <div className="grid gap-sm rounded-sm border border-border p-sm">
                <label htmlFor={`${ids}-source`} className="ui-filter-label">
                  <span>Source</span>
                </label>
                <Dropdown
                  id={`${ids}-source`}
                  value={place.source_id}
                  onChange={(value) => setPlace({ ...place, source_id: value })}
                  options={sources.map((source) => ({
                    value: source.id,
                    label: source.name,
                  }))}
                />
                <label className="ui-filter-label">
                  <span>Where (page, section, table, figure…) · required</span>
                  <input
                    className="ui-search-input font-normal"
                    value={place.locator}
                    placeholder="e.g. Table 1"
                    onChange={(event) =>
                      setPlace({ ...place, locator: event.target.value })
                    }
                  />
                </label>
                <label className="ui-filter-label">
                  <span>Quote (exact words, optional)</span>
                  <TextArea
                    rows={2}
                    value={place.quote}
                    onChange={(value) => setPlace({ ...place, quote: value })}
                  />
                </label>
                <label className="ui-filter-label">
                  <span>Says (what this place states) · required</span>
                  <TextArea
                    rows={2}
                    value={place.statement}
                    onChange={(value) =>
                      setPlace({ ...place, statement: value })
                    }
                  />
                </label>
                <label htmlFor={`${ids}-support`} className="ui-filter-label">
                  <span>Kind</span>
                </label>
                <Dropdown
                  id={`${ids}-support`}
                  value={place.support}
                  onChange={(value) => setPlace({ ...place, support: value })}
                  options={supportOptions}
                />
                <p className="ui-detail-note">
                  Supports or contradicts counts in the public “Reported in N
                  studies” note; context does not.
                </p>
              </div>
            )}
          </div>
        )}

        <div className="mt-lg flex flex-wrap justify-end gap-sm">
          <Button variant="secondary" onClick={onClose}>
            {canLink ? 'Cancel' : 'Done'}
          </Button>
          <Button disabled={!canLink} onClick={link}>
            {mode === 'pick' && ticked.length > 1
              ? `Link ${ticked.length}`
              : 'Link'}
          </Button>
        </div>
      </div>
    </div>
  );
}

export default LinkPopup;
