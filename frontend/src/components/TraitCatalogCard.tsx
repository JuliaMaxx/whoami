import StatPill from './StatPill';
import TeaserCard from './TeaserCard';
import type { TraitCatalogSummary } from '../types/api';
import { formatEvidenceLabel } from '../utils/formatLabels';

type Props = {
  trait: TraitCatalogSummary;
  // Where the card links; null shows it without a link (the curator
  // preview). Default: the trait's page.
  to?: string | null;
};

// One trait on the catalog page.
function TraitCatalogCard({ trait, to }: Props) {
  return (
    <TeaserCard
      to={to === null ? undefined : (to ?? `/traits/${trait.id}`)}
      eyebrow={trait.category}
      title={trait.name}
      description={trait.simple_summary}
      footer={
        <>
          <StatPill
            label="Evidence"
            value={formatEvidenceLabel(trait.evidence_level)}
            tone="accent"
            tooltip="Evidence describes how strong the overall research support is for this trait model."
          />
          <StatPill
            label="Keywords"
            value={String(trait.keywords.length)}
            tooltip="Keywords are alternate names or search terms for this trait in the catalog."
          />
        </>
      }
    />
  );
}

export default TraitCatalogCard;
