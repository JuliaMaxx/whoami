import { type FormEvent, useId, useState } from 'react';

import type {
  ApproveRequest,
  ApproveResponse,
  CatalogName,
} from '../../types/api';
import Button from '../Button';

const REVIEWER_KEY = 'whoami.reviewer';

// The page adds the content hash of the entry it shows (`expected_sha256`).
export type ApproveChoice = Omit<ApproveRequest, 'expected_sha256'>;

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
  // The entry's own catalog: the folder it sits in, or its provenance method
  // for a draft. The backend refuses any other catalog. The page remounts the
  // bar per entry, so this initial choice never carries over to another one.
  defaultCatalog: CatalogName;
  hasErrors: boolean;
  isDirty: boolean;
  isApproving: boolean;
  result: ApproveResponse | null;
  errorMessage: string;
  onApprove: (request: ApproveChoice) => void;
};

function ApproveBar({
  defaultCatalog,
  hasErrors,
  isDirty,
  isApproving,
  result,
  errorMessage,
  onApprove,
}: Props) {
  const reviewerId = useId();
  const catalogId = useId();
  const [reviewer, setReviewer] = useState(storedReviewer);
  const [catalog, setCatalog] = useState<CatalogName>(defaultCatalog);
  const [force, setForce] = useState(false);
  const name = reviewer.trim();
  const canApprove = name.length > 0 && !isApproving && !isDirty;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canApprove) {
      return;
    }

    rememberReviewer(name);
    onApprove({
      reviewer: name,
      catalog,
      force: hasErrors && force,
      overwrite: false,
    });
  }

  return (
    <form className="ui-panel" onSubmit={handleSubmit}>
      <p className="ui-eyebrow">approval</p>
      <div className="mt-sm grid gap-sm md:grid-cols-[minmax(0,1fr)_minmax(0,10rem)_auto_auto] md:items-end">
        <label htmlFor={reviewerId} className="ui-filter-label">
          <span>Reviewer</span>
          <input
            id={reviewerId}
            className="ui-search-input font-normal"
            value={reviewer}
            onChange={(event) => setReviewer(event.target.value)}
            placeholder="Your name"
            autoComplete="name"
          />
        </label>

        <label htmlFor={catalogId} className="ui-filter-label">
          <span>Catalog</span>
          <select
            id={catalogId}
            className="ui-search-input font-normal"
            value={catalog}
            onChange={(event) =>
              setCatalog(
                event.target.value === 'manual' ? 'manual' : 'pipeline',
              )
            }
          >
            <option value="pipeline">Pipeline</option>
            <option value="manual">Manual</option>
          </select>
        </label>

        <label
          className={`flex items-center gap-2xs py-sm text-sm ${
            hasErrors ? 'text-content-muted' : 'text-content-faint'
          }`}
        >
          <input
            type="checkbox"
            className="accent-brand"
            checked={hasErrors && force}
            disabled={!hasErrors}
            onChange={(event) => setForce(event.target.checked)}
          />
          Force past check errors
        </label>

        <Button type="submit" disabled={!canApprove}>
          {isApproving ? 'Approving...' : 'Approve'}
        </Button>
      </div>

      <p className="ui-detail-note mt-sm">
        A {defaultCatalog} entry is approved into the {defaultCatalog} catalog
        only. The checks run again on approval but read only the cached RefSNP
        records; they do not fetch markers or re-verify the quoted passages
        against the papers, so read the Evidence tab first.
      </p>

      {isDirty ? (
        <p className="ui-detail-note mt-sm">
          Save the edits first: approval reads the file on disk and is refused
          if it differs from the version shown here.
        </p>
      ) : null}

      {isApproving ? (
        <p className="ui-detail-note mt-sm" role="status">
          Approving...
        </p>
      ) : null}

      {result ? (
        <p
          className="ui-panel-accent mt-md text-sm leading-regular text-content break-words"
          role="status"
        >
          Approved into the {result.summary.location} catalog
          {result.summary.reviewer ? ` by ${result.summary.reviewer}` : ''}.
          File{' '}
          <span className="font-mono text-xs break-all">{result.path}</span> ·
          sha256{' '}
          <span className="font-mono text-xs">
            {result.approved_sha256.slice(0, 12)}
          </span>
        </p>
      ) : null}

      {errorMessage ? (
        <p className="ui-panel-error mt-md" role="alert">
          {errorMessage}
        </p>
      ) : null}
    </form>
  );
}

export default ApproveBar;
