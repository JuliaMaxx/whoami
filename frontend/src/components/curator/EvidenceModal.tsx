import { useEffect, useId, useRef } from 'react';

import Button from '../Button';
import SourceLink from '../SourceLink';
import type { ShownEvidence } from './EntryEvidence';
import FindingCard from './FindingCard';

type Props = {
  evidence: ShownEvidence;
  // A finding's or a source's id.
  id: string;
  onClose: () => void;
  // Leaves the editor for the Evidence tab, at this row.
  onOpenTab: () => void;
};

// One place or source over the page, so the curator checks the evidence of
// a text without leaving it: close it and go on reviewing.
function EvidenceModal({ evidence, id, onClose, onOpenTab }: Props) {
  const ids = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });
  useEffect(() => {
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    dialogRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        // Only this overlay: a link popup under it stays open.
        event.stopImmediatePropagation();
        closeRef.current();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      opener?.focus({ preventScroll: true });
    };
  }, []);

  const finding = evidence.findings.find((item) => item.id === id);
  const source = evidence.sources.find(
    (item) => item.id === (finding ? finding.source_id : id),
  );

  return (
    <div
      className="ui-modal-backdrop"
      // Above a link popup it was opened from.
      style={{ zIndex: 55 }}
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) {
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
        <h2
          id={`${ids}-title`}
          className="mb-sm text-lg font-semibold text-content"
        >
          {finding ? 'Place in a source' : 'Source'}
        </h2>
        {finding ? (
          <FindingCard finding={finding} source={source} />
        ) : source ? (
          <div className="grid gap-2xs">
            {source.url ? (
              <SourceLink source={source} />
            ) : (
              <div className="ui-panel-subtle">
                <p className="ui-item-title">{source.name}</p>
                <p className="ui-item-body">{source.reference}</p>
                <p className="ui-detail-note">{source.notes}</p>
              </div>
            )}
            <p className="ui-detail-note break-words">
              {source.id}
              {source.doi ? ` · DOI ${source.doi}` : ''}
              {source.pmid ? ` · PMID ${source.pmid}` : ''}
            </p>
          </div>
        ) : (
          <p className="ui-item-body">{id} is not in this entry’s evidence.</p>
        )}
        <div className="mt-lg flex flex-wrap justify-end gap-sm">
          <Button variant="secondary" onClick={onOpenTab}>
            Open in the Evidence tab
          </Button>
          <Button onClick={onClose}>Close</Button>
        </div>
      </div>
    </div>
  );
}

export default EvidenceModal;
