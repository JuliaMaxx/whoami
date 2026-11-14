import type { OutcomeTone } from '../types/api';
import InfoTooltip from './InfoTooltip';

type Props = {
  tone: OutcomeTone;
  label: string;
  tooltip?: string;
};

const toneClasses: Record<OutcomeTone, string> = {
  likely: 'ui-badge-success',
  less_likely: 'ui-badge-danger',
  uncertain: 'ui-badge-warning',
};

function ResultToneBadge({ tone, label, tooltip }: Props) {
  return (
    <span className={`ui-result-badge ${toneClasses[tone]}`}>
      {label}
      {tooltip ? <InfoTooltip content={tooltip} /> : null}
    </span>
  );
}

export default ResultToneBadge;
