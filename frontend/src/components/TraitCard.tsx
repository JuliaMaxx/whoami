import { Link } from 'react-router-dom';
import type { TraitAnalysisSummary } from '../types/api';
import { formatEvidenceLabel, formatMarkersFound } from '../utils/formatLabels';
import ResultToneBadge from './ResultToneBadge';
import StatPill from './StatPill';

type Props = {
  trait: TraitAnalysisSummary;
};

function TraitCard({ trait }: Props) {
  const missingCount = trait.marker_statuses.filter(
    (marker) => marker.status === 'missing',
  ).length;

  return (
    <Link
      to={`/analysis/traits/${trait.trait_id}`}
      className="group ui-card-link"
    >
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
    </Link>
  );
}

export default TraitCard;
