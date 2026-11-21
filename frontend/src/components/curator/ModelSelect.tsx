import type { ModelInfo } from '../../types/api';
import { TEMPLATE_ONLY } from '../../utils/models';

type Props = {
  id?: string;
  models: ModelInfo[];
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  // The research forms may draft without a model; a redraft always uses one.
  allowTemplate?: boolean;
};

function describe(model: ModelInfo) {
  const time =
    model.median_seconds === null || model.median_seconds === undefined
      ? ''
      : `, about ${Math.round(model.median_seconds)} s per draft`;
  return model.available
    ? `${model.label}${time}`
    : `${model.label} (not available: ${model.problem ?? 'no answer'})`;
}

function ModelSelect({
  id,
  models,
  value,
  onChange,
  disabled = false,
  allowTemplate = true,
}: Props) {
  const chosen = models.find((model) => model.id === value);

  return (
    <div className="grid gap-4xs">
      <select
        id={id}
        aria-label={id ? undefined : 'Model that writes the text'}
        className="ui-search-input font-normal"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
      >
        {allowTemplate ? (
          <option value={TEMPLATE_ONLY}>No model (template text)</option>
        ) : null}
        {models.map((model) => (
          <option key={model.id} value={model.id} disabled={!model.available}>
            {describe(model)}
          </option>
        ))}
      </select>
      {chosen?.notes ? <p className="ui-detail-note">{chosen.notes}</p> : null}
    </div>
  );
}

export default ModelSelect;
