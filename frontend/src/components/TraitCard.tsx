import { Link } from 'react-router-dom';
import type { TraitAnalysisSummary } from '../types/api';
import { formatEvidenceLabel, formatMarkersFound } from '../utils/formatLabels';
import ResultToneBadge from './ResultToneBadge';
import StatPill from './StatPill';

type Props = {
  trait: TraitAnalysisSummary;
  // Where the card links; null shows the same card without a link (the
  // curator preview). Default: the trait's result page.
  to?: string | null;
};

function TraitCard({ trait, to }: Props) {
  const missingCount = trait.marker_statuses.filter(
    (marker) => marker.status === 'missing',
  ).length;

  const content = (
    <>
      <div className="flex items-start justify-between gap-md">
        <div>
          <p className="ui-eyebrow">{trait.category}</p>
          <h3 className="ui-card-link-heading">{trait.name}</h3>
          <p className="leading-regular ui-paragraph-subtle">
            {trait.description}
          </p>
        </div>
        <ResultToneBadge
          tone={trait.tone}
          label={trait.outcome_label}
          tooltip={trait.result_badge_tooltip}
        />
      </div>

      <div>
        <div className="ui-pill-collection">
          <StatPill
            label="Evidence"
            value={formatEvidenceLabel(trait.evidence_level)}
            tooltip={trait.evidence_note}
          />
          <StatPill
            label="Markers found"
            value={formatMarkersFound(trait.markers_found, trait.markers_total)}
            tone="accent"
            tooltip="How many of this trait's markers had a usable call in your uploaded DNA file."
          />
          <StatPill
            label="Missing markers"
            value={String(missingCount)}
            tooltip="Markers used by this trait that were not present in your uploaded DNA file."
          />
        </div>
      </div>
    </>
  );

  if (to === null) {
    return (
      <div className="ui-card-static" data-tooltip-boundary>
        {content}
      </div>
    );
  }

  return (
    <Link
      to={to ?? `/analysis/traits/${trait.trait_id}`}
      className="group ui-card-link"
      data-tooltip-boundary
    >
      {content}
    </Link>
  );
}

export default TraitCard;
