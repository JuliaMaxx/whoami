import type { ModelInfo } from '../../types/api';
import { TEMPLATE_ONLY } from '../../utils/models';
import { duration } from '../../utils/runs';
import Dropdown, { type DropdownOption } from '../Dropdown';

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
      : `, about ${duration(model.median_seconds)} per draft`;
  return model.available
    ? `${model.label}${time}`
    : `${model.label} (not available)`;
}

// The model picker: a model that does not answer stays listed, disabled,
// with the reason; each model's notes (size, GPU) sit under its name.
function ModelSelect({
  id,
  models,
  value,
  onChange,
  disabled = false,
  allowTemplate = true,
}: Props) {
  const chosen = models.find((model) => model.id === value);
  const options: DropdownOption<string>[] = [
    ...(allowTemplate
      ? [{ value: TEMPLATE_ONLY, label: 'No model (template text)' }]
      : []),
    ...models.map((model) => ({
      value: model.id,
      label: describe(model),
      disabled: !model.available,
      reason: model.problem ?? 'no answer',
      description: model.notes || undefined,
    })),
  ];

  return (
    <div className="grid min-w-0 gap-4xs">
      <Dropdown
        id={id}
        ariaLabel={id ? undefined : 'Model that writes the text'}
        options={options}
        value={value}
        onChange={onChange}
        disabled={disabled}
        placeholder={models.length === 0 ? 'Loading models…' : 'Choose a model'}
      />
      {chosen?.notes ? <p className="ui-detail-note">{chosen.notes}</p> : null}
    </div>
  );
}

export default ModelSelect;
