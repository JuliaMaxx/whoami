import StatPill from './StatPill';
import TeaserCard from './TeaserCard';
import type { RsidCatalogItem } from '../types/api';
import { formatEvidenceLabel } from '../utils/formatLabels';

type Props = {
  rsid: RsidCatalogItem;
  // Where the card links; null shows it without a link (the curator
  // preview). Default: the marker's page.
  to?: string | null;
};

// One marker on the rsID catalog page.
function RsidCatalogCard({ rsid, to }: Props) {
  return (
    <TeaserCard
      to={to === null ? undefined : (to ?? `/rsids/${rsid.rsid}`)}
      eyebrow={rsid.gene ?? 'genetic marker'}
      title={rsid.rsid}
      description={rsid.plain_english_summary}
      size="lg"
      footer={
        <>
          {rsid.evidence_level ? (
            <StatPill
              label="Evidence"
              value={formatEvidenceLabel(rsid.evidence_level)}
              tone="accent"
              tooltip="Strongest evidence level among the catalog traits that use this rsID."
            />
          ) : null}
          <StatPill
            label="Linked traits"
            value={String(rsid.trait_count)}
            tooltip="How many current trait models use this marker."
          />
        </>
      }
    />
  );
}

export default RsidCatalogCard;
