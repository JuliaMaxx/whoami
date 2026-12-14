import { useId, useState } from 'react';

import type { EntryRef } from '../../hooks/useCuratorEntry';
import type { EntrySummary } from '../../types/api';
import Button from '../Button';
import EntryStateBadge from './EntryStateBadge';

type Props = {
  entries: EntrySummary[];
  selected: EntryRef | null;
  isLoading: boolean;
  errorMessage: string;
  // False when the curator kept the edits of the open entry.
  onSelect: (entry: EntrySummary) => Promise<boolean>;
  onReload: () => void;
};

type Filter =
  | 'all'
  | 'pipeline-drafts'
  | 'manual-drafts'
  | 'pipeline'
  | 'manual';

const filters: { value: Filter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'pipeline-drafts', label: 'Pipeline drafts' },
  { value: 'manual-drafts', label: 'Manual drafts' },
  { value: 'pipeline', label: 'Pipeline catalog' },
  { value: 'manual', label: 'Manual catalog' },
];

function groupOf(entry: EntrySummary): Exclude<Filter, 'all'> {
  if (entry.location !== 'drafts') {
    return entry.location;
  }
  return entry.method === 'manual' ? 'manual-drafts' : 'pipeline-drafts';
}

const stateWords: Record<EntrySummary['state'], string> = {
  draft: 'draft',
  approved: 'approved',
  edited: 'needs re-approval edited',
  invalid: 'invalid broken',
};

function matches(entry: EntrySummary, query: string) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const text = [
    entry.name,
    entry.trait_id,
    ...(entry.rsids ?? []),
    stateWords[entry.state],
    entry.method ?? '',
  ]
    .join(' ')
    .toLowerCase();
  return words.every((word) => text.includes(word));
}

function Item({
  entry,
  isSelected,
  onSelect,
}: {
  entry: EntrySummary;
  isSelected: boolean;
  onSelect: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        aria-pressed={isSelected}
        onClick={onSelect}
        className={`w-full rounded-sm border p-sm text-left ui-interactive-border-accent ${
          isSelected
            ? 'border-brand-line bg-brand-soft'
            : 'border-border bg-surface-overlay-muted'
        }`}
      >
        <span className="flex flex-wrap items-center justify-between gap-2xs">
          <span className="ui-item-title min-w-0 wrap-anywhere">
            {entry.name}
          </span>
          <EntryStateBadge state={entry.state} />
        </span>
        <span className="mt-4xs flex flex-wrap items-center gap-2xs text-xs text-content-faint">
          <span className="wrap-anywhere">{entry.trait_id}</span>
          {entry.missing ? (
            <span className="ui-result-badge ui-badge-warning px-2xs py-0">
              {entry.missing} missing
            </span>
          ) : null}
          {entry.errors ? (
            <span className="ui-result-badge ui-badge-danger px-2xs py-0">
              {entry.errors} error{entry.errors === 1 ? '' : 's'}
            </span>
          ) : null}
          {entry.warnings ? (
            <span className="ui-result-badge ui-badge-neutral px-2xs py-0">
              {entry.warnings} warning{entry.warnings === 1 ? '' : 's'}
            </span>
          ) : null}
        </span>
        {entry.error ? (
          <span className="mt-2xs block text-xs leading-regular text-warning-content wrap-anywhere">
            {entry.error}
          </span>
        ) : null}
      </button>
    </li>
  );
}

// Every draft and catalog entry: search by name, id, rsID or state, filter
// by kind, grouped with counts. On a wide screen it is a sticky column with
// its own scroll; on a phone it folds into one bar and folds again after a
// pick, so the workspace comes right after it.
function EntryList({
  entries,
  selected,
  isLoading,
  errorMessage,
  onSelect,
  onReload,
}: Props) {
  const ids = useId();
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [isOpen, setIsOpen] = useState(!selected);
  // An entry picked from elsewhere (a link, a finished run) folds the list
  // on a phone too, as a pick from the list does.
  const selectedKey = selected
    ? `${selected.location}/${selected.method ?? ''}/${selected.traitId}`
    : '';
  const [seenKey, setSeenKey] = useState(selectedKey);
  if (selectedKey !== seenKey) {
    setSeenKey(selectedKey);
    if (selectedKey) {
      setIsOpen(false);
    }
  }
  const current = entries.find(
    (entry) =>
      selected?.location === entry.location &&
      selected.traitId === entry.trait_id &&
      (entry.location !== 'drafts' || selected.method === entry.method),
  );
  const shown = entries.filter(
    (entry) =>
      (filter === 'all' || groupOf(entry) === filter) && matches(entry, query),
  );
  const groups = filters
    .filter((item) => item.value !== 'all')
    .map((item) => ({
      ...item,
      items: shown.filter((entry) => groupOf(entry) === item.value),
    }))
    .filter((group) => group.items.length > 0 || filter === group.value);

  return (
    <section className="ui-panel p-md lg:sticky lg:top-md lg:flex lg:max-h-[calc(100vh-2rem)] lg:flex-col">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-sm text-left lg:hidden"
        aria-expanded={isOpen}
        aria-controls={`${ids}-list`}
        onClick={() => setIsOpen((open) => !open)}
      >
        <span className="min-w-0 truncate text-sm font-semibold text-content">
          Entries{current ? ` · ${current.name}` : ''}
        </span>
        <span
          aria-hidden="true"
          className={`ui-transition text-content-faint ${isOpen ? 'rotate-90' : ''}`}
        >
          ▸
        </span>
      </button>

      <div
        id={`${ids}-list`}
        className={`${isOpen ? 'mt-sm flex' : 'hidden'} min-h-0 flex-col gap-sm lg:mt-0 lg:flex`}
      >
        <div className="flex items-center gap-2xs">
          <input
            type="search"
            className="ui-search-input min-w-0 flex-1"
            placeholder="Search name, id, rsID, state"
            aria-label="Search entries"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <Button
            variant="secondary"
            className="px-sm"
            onClick={onReload}
            disabled={isLoading}
            aria-label="Refresh the list"
            title="Refresh the list"
          >
            ↻
          </Button>
        </div>
        <div className="flex flex-wrap gap-4xs" role="group" aria-label="Show">
          {filters.map((item) => (
            <button
              key={item.value}
              type="button"
              aria-pressed={filter === item.value}
              onClick={() => setFilter(item.value)}
              className={`rounded-full border px-sm py-4xs text-xs ui-transition ${
                filter === item.value
                  ? 'border-brand-line bg-brand-soft text-content'
                  : 'border-border text-content-subtle hover:border-brand-line'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {errorMessage ? (
          <p className="ui-panel-error" role="alert">
            {errorMessage}
          </p>
        ) : null}
        {isLoading && entries.length === 0 ? (
          <p className="ui-detail-note" role="status">
            Loading entries…
          </p>
        ) : null}

        <div className="grid min-h-0 gap-md lg:overflow-y-auto lg:overscroll-contain lg:pr-2xs">
          {groups.map((group) => (
            <div key={group.value}>
              <p className="ui-eyebrow">
                {group.label} · {group.items.length}
              </p>
              {group.items.length === 0 ? (
                <p className="ui-detail-note mt-2xs">Nothing here.</p>
              ) : (
                <ul className="mt-2xs grid gap-2xs">
                  {group.items.map((entry) => (
                    <Item
                      key={`${entry.location}/${entry.method ?? ''}/${entry.trait_id}`}
                      entry={entry}
                      isSelected={
                        selected?.location === entry.location &&
                        selected.traitId === entry.trait_id &&
                        (entry.location !== 'drafts' ||
                          selected.method === entry.method)
                      }
                      onSelect={() => {
                        void onSelect(entry).then((picked) => {
                          if (picked) {
                            setIsOpen(false);
                          }
                        });
                      }}
                    />
                  ))}
                </ul>
              )}
            </div>
          ))}
          {groups.length === 0 && !isLoading ? (
            <p className="ui-detail-note">No entry matches.</p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export default EntryList;
