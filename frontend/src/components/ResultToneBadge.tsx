import type { OutcomeTone } from '../types/api';
import InfoTooltip from './InfoTooltip';

type Props = {
  tone: OutcomeTone;
  label: string;
  tooltip?: string;
};

// "Slow" or "Darker eyes" is a trait, not bad news: likely and less likely
// share one neutral badge; uncertain stays amber.
const toneClasses: Record<OutcomeTone, string> = {
  likely: 'ui-badge-neutral',
  less_likely: 'ui-badge-neutral',
  uncertain: 'ui-badge-warning',
};

function ResultToneBadge({ tone, label, tooltip }: Props) {
  return (
    <span
      // Never squeezed into a column of letters next to a long title.
      className={`ui-result-badge shrink-0 whitespace-nowrap ${toneClasses[tone]}`}
    >
      {label}
      {tooltip ? <InfoTooltip content={tooltip} /> : null}
    </span>
  );
}

export default ResultToneBadge;
