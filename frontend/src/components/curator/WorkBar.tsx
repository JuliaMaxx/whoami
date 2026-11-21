import type { ReactNode } from 'react';

import Button from '../Button';

type Props<T extends string> = {
  isDirty: boolean;
  // Save and Discard show only where the edits are made (the Edit tab), and
  // only while there is something to save.
  showSave: boolean;
  isSaving: boolean;
  onSave: () => void;
  // Drops the unsaved edits: the entry goes back to the saved file.
  onDiscard: () => void;
  saveErrors: string[];
  tabs: { value: T; label: string }[];
  tab: T;
  onTab: (tab: T) => void;
  // Ids for the tab list: `${idPrefix}-tab-${value}` and `${idPrefix}-panel`.
  idPrefix: string;
  // Shown after the tabs, e.g. the "Preview beside" checkbox.
  children?: ReactNode;
};

// The bar that stays in view while an entry is open: the tabs, and Save and
// Discard while editing. Approval is done once per entry, so it lives in the
// header card.
function WorkBar<T extends string>({
  isDirty,
  showSave,
  isSaving,
  onSave,
  onDiscard,
  saveErrors,
  tabs,
  tab,
  onTab,
  idPrefix,
  children,
}: Props<T>) {
  return (
    <>
      <div
        className="sticky top-2xs z-30 flex flex-wrap items-center gap-sm rounded-md border border-border-strong bg-app/95 p-sm shadow-box backdrop-blur-sm"
        data-tooltip-boundary
      >
        <div className="max-w-full min-w-0 overflow-x-auto">
          <div
            className="ui-segmented-control w-max"
            role="tablist"
            aria-label="Entry views"
            onKeyDown={(event) => {
              // Arrow keys move between the tabs, as a tab list does.
              const step =
                event.key === 'ArrowRight'
                  ? 1
                  : event.key === 'ArrowLeft'
                    ? -1
                    : 0;
              if (!step) {
                return;
              }
              event.preventDefault();
              const index = tabs.findIndex((item) => item.value === tab);
              const next =
                tabs[(index + step + tabs.length) % tabs.length].value;
              onTab(next);
              document.getElementById(`${idPrefix}-tab-${next}`)?.focus();
            }}
          >
            {tabs.map((item) => (
              <button
                key={item.value}
                id={`${idPrefix}-tab-${item.value}`}
                type="button"
                role="tab"
                aria-selected={tab === item.value}
                tabIndex={tab === item.value ? 0 : -1}
                aria-controls={`${idPrefix}-panel`}
                onClick={() => onTab(item.value)}
                className={`ui-segmented-control-option whitespace-nowrap ${
                  tab === item.value
                    ? 'ui-segmented-control-option-active'
                    : 'ui-segmented-control-option-inactive'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        {children}
        {showSave && isDirty ? (
          <div className="ml-auto flex flex-wrap gap-sm">
            <Button disabled={isSaving} onClick={onSave}>
              {isSaving ? 'Saving…' : 'Save'}
            </Button>
            <Button variant="secondary" disabled={isSaving} onClick={onDiscard}>
              Discard
            </Button>
          </div>
        ) : null}
      </div>

      {saveErrors.length > 0 ? (
        <div className="ui-panel-error" role="alert">
          <p className="font-semibold">The entry was not saved.</p>
          <ul className="mt-2xs grid gap-4xs">
            {saveErrors.map((problem, index) => (
              <li key={`${index}-${problem}`}>{problem}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </>
  );
}

export default WorkBar;
