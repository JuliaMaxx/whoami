import type { EntryRef } from '../../hooks/useCuratorEntry';
import type { EntryLocation, EntrySummary } from '../../types/api';
import Button from '../Button';
import EntryStateBadge from './EntryStateBadge';

type Props = {
  entries: EntrySummary[];
  selected: EntryRef | null;
  isLoading: boolean;
  errorMessage: string;
  onSelect: (entry: EntrySummary) => void;
  onReload: () => void;
};

const groups: { location: EntryLocation; title: string }[] = [
  { location: 'drafts', title: 'Drafts' },
  { location: 'pipeline', title: 'Pipeline catalog' },
  { location: 'manual', title: 'Manual catalog' },
];

function EntryList({
  entries,
  selected,
  isLoading,
  errorMessage,
  onSelect,
  onReload,
}: Props) {
  return (
    <section className="ui-panel">
      <div className="flex flex-wrap items-start justify-between gap-sm">
        <div>
          <p className="ui-eyebrow">entries</p>
          <h2 className="ui-section-title">Drafts and catalogs</h2>
        </div>
        <Button variant="secondary" onClick={onReload} disabled={isLoading}>
          Refresh
        </Button>
      </div>

      {errorMessage ? (
        <p className="ui-panel-error mt-md" role="alert">
          {errorMessage}
        </p>
      ) : null}

      {isLoading && entries.length === 0 ? (
        <p className="ui-item-body" role="status">
          Loading entries...
        </p>
      ) : null}

      <div
        className={
          isLoading && entries.length === 0 ? 'hidden' : 'mt-lg grid gap-lg'
        }
      >
        {groups.map((group) => {
          const items = entries.filter(
            (entry) => entry.location === group.location,
          );

          return (
            <div key={group.location}>
              <p className="ui-eyebrow">
                {group.title} · {items.length}
              </p>
              {items.length === 0 ? (
                <p className="ui-item-body-faint">Nothing here.</p>
              ) : (
                <ul className="mt-2xs grid gap-2xs">
                  {items.map((entry) => {
                    const isSelected =
                      selected?.location === entry.location &&
                      selected.traitId === entry.trait_id;

                    return (
                      <li key={`${entry.location}/${entry.trait_id}`}>
                        <button
                          type="button"
                          aria-pressed={isSelected}
                          onClick={() => onSelect(entry)}
                          className={`w-full text-left ui-interactive-border-accent ${
                            isSelected ? 'ui-panel-accent' : 'ui-panel-subtle'
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2xs">
                            <span className="ui-item-title">{entry.name}</span>
                            <EntryStateBadge state={entry.state} />
                          </div>
                          <p className="ui-detail-note mt-2xs">
                            {entry.trait_id}
                            {entry.method ? ` · ${entry.method}` : ''} · errors{' '}
                            {entry.errors} · warnings {entry.warnings}
                          </p>
                          {entry.error ? (
                            <p className="mt-2xs text-xs leading-regular text-warning-content break-words">
                              {entry.error}
                            </p>
                          ) : null}
                          {entry.state === 'edited' ? (
                            <p className="mt-2xs text-xs leading-regular text-warning-content">
                              Changed on disk since it was approved; the catalog
                              does not serve it until it is approved again.
                            </p>
                          ) : null}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default EntryList;
