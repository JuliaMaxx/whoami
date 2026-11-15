import type { EntryState } from '../../types/api';

// "edited" is an approved file changed on disk: its hash no longer matches,
// so the catalog stops serving it until a curator approves it again.
const badges: Record<EntryState, { label: string; className: string }> = {
  draft: { label: 'draft', className: 'ui-badge-warning' },
  approved: { label: 'approved', className: 'ui-badge-success' },
  edited: { label: 'needs re-approval', className: 'ui-badge-danger' },
};

type Props = {
  state: EntryState;
};

function EntryStateBadge({ state }: Props) {
  const badge = badges[state];

  return (
    <span className={`ui-result-badge ${badge.className}`}>{badge.label}</span>
  );
}

export default EntryStateBadge;
