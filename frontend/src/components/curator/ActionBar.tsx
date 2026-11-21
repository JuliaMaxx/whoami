import { type FormEvent, useId, useState } from 'react';

import type { ApproveResponse, CatalogName } from '../../types/api';
import { formatCatalogLabel } from '../../utils/formatLabels';
import { projectPath } from '../../utils/runs';
import Button from '../Button';
import Checkbox from '../Checkbox';

const REVIEWER_KEY = 'whoami.reviewer';

function storedReviewer() {
  try {
    return window.localStorage.getItem(REVIEWER_KEY) ?? '';
  } catch {
    return '';
  }
}

function rememberReviewer(name: string) {
  try {
    window.localStorage.setItem(REVIEWER_KEY, name);
  } catch {
    // Remembering the name is a convenience only.
  }
}

type Props = {
  // The entry's own catalog: an entry is approved into its method's catalog
  // only, so this is not a choice.
  catalog: CatalogName;
  // Unsaved edits: approval reads the file on disk, so it waits for a save.
  isDirty: boolean;
  // An approved file is served as it is: approving it again changes nothing.
  approved: boolean;
  // How many checks report an error, and how to show them (the Evidence tab).
  errorCount: number;
  onShowChecks: () => void;
  // Why approval cannot happen yet ('' when it can), e.g. things missing.
  approveBlocked: string;
  isApproving: boolean;
  result: ApproveResponse | null;
  errorMessage: string;
  onApprove: (reviewer: string, force: boolean) => void;
  // Only a draft can be deleted; without it there is no button.
  onDelete?: () => void;
};

// The approval row of the entry's header card: the reviewer, Approve and,
// for a draft, Delete draft.
function ActionBar({
  catalog,
  isDirty,
  approved,
  errorCount,
  onShowChecks,
  approveBlocked,
  isApproving,
  result,
  errorMessage,
  onApprove,
  onDelete,
}: Props) {
  const reviewerId = useId();
  const [reviewer, setReviewer] = useState(storedReviewer);
  const [force, setForce] = useState(false);
  const name = reviewer.trim();
  const hasErrors = errorCount > 0;
  const waits = isDirty
    ? 'save the edits first: approval reads the file on disk'
    : approveBlocked ||
      (hasErrors && !force ? 'the checks report errors' : '') ||
      (name ? '' : 'type your name as the reviewer');
  const isDone = approved && !isDirty;
  const note = isApproving
    ? ''
    : isDone
      ? 'Approved. Edit and save it to approve it again. '
      : waits
        ? `Approval waits: ${waits}. `
        : '';
  const catalogLabel = formatCatalogLabel(catalog);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (waits || isDone || isApproving) {
      return;
    }
    rememberReviewer(name);
    onApprove(name, hasErrors && force);
  }

  return (
    <>
      <form
        className="mt-md border-t border-border pt-md"
        data-tooltip-boundary
        onSubmit={handleSubmit}
      >
        <div className="flex flex-wrap items-center gap-sm">
          {/* At least 12rem wide: on a phone it takes a row of its own. */}
          <label
            htmlFor={reviewerId}
            className="flex min-w-[12rem] flex-1 items-center gap-2xs text-xs font-semibold text-content-subtle"
          >
            <span className="shrink-0">Reviewer</span>
            <input
              id={reviewerId}
              className="ui-search-input py-2xs font-normal"
              value={reviewer}
              onChange={(event) => setReviewer(event.target.value)}
              placeholder="Your name"
              autoComplete="name"
            />
          </label>
          <Button
            type="submit"
            disabled={Boolean(waits) || isDone || isApproving}
          >
            {isApproving ? 'Approving…' : `Approve → ${catalogLabel} catalog`}
          </Button>
          {hasErrors ? (
            <Checkbox
              checked={force}
              onChange={setForce}
              label="Force past check errors"
              tooltip="Approve although the automatic checks report errors."
            />
          ) : null}
          {onDelete ? (
            <Button variant="danger" className="ml-auto" onClick={onDelete}>
              Delete draft
            </Button>
          ) : null}
        </div>
        {note || hasErrors ? (
          <p className="ui-detail-note mt-2xs wrap-anywhere">
            {note}
            {hasErrors ? (
              <button type="button" className="ui-link" onClick={onShowChecks}>
                See the {errorCount} check error{errorCount === 1 ? '' : 's'}
              </button>
            ) : null}
          </p>
        ) : null}
      </form>

      {result ? (
        <p
          className="mt-sm rounded-sm border border-success-line bg-success-soft p-md text-sm leading-regular text-success-content wrap-anywhere"
          role="status"
        >
          Approved into the {result.summary.location} catalog
          {result.summary.reviewer ? ` by ${result.summary.reviewer}` : ''}.
          File{' '}
          <span className="font-mono text-xs">{projectPath(result.path)}</span>{' '}
          · sha256{' '}
          <span className="font-mono text-xs">
            {result.approved_sha256.slice(0, 12)}
          </span>
        </p>
      ) : null}
      {errorMessage ? (
        <p className="ui-panel-error mt-sm" role="alert">
          {errorMessage}
        </p>
      ) : null}
    </>
  );
}

export default ActionBar;
