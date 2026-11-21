import type { ReactNode } from 'react';

import InfoTooltip from './InfoTooltip';

type Props = {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
  // What ticking it does; shown behind an "i" next to the label.
  tooltip?: string;
  disabled?: boolean;
  className?: string;
  // A fuller name for screen readers when the visible label repeats (one
  // "Compare" per run).
  ariaLabel?: string;
};

// The app's one checkbox: the styled box, its label and an explanation. The
// tooltip sits outside the label, so tapping the "i" never ticks the box.
function Checkbox({
  checked,
  onChange,
  label,
  tooltip,
  disabled = false,
  className = '',
  ariaLabel,
}: Props) {
  return (
    <span className={`inline-flex items-center gap-2xs ${className}`.trim()}>
      <label
        className={`flex items-center gap-2xs text-sm ${
          disabled ? 'text-content-faint' : 'text-content-muted'
        }`}
      >
        <input
          type="checkbox"
          className="ui-checkbox"
          checked={checked}
          disabled={disabled}
          aria-label={ariaLabel}
          onChange={(event) => onChange(event.target.checked)}
        />
        {label}
      </label>
      {tooltip ? <InfoTooltip content={tooltip} /> : null}
    </span>
  );
}

export default Checkbox;
