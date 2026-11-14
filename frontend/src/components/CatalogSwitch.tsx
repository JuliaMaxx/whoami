import { useAnalysisSession } from '../context/useAnalysisSession';
import type { CatalogName } from '../types/api';
import InfoTooltip from './InfoTooltip';

const options: { value: CatalogName; label: string }[] = [
  { value: 'pipeline', label: 'Pipeline' },
  { value: 'manual', label: 'Manual' },
];

function CatalogSwitch() {
  const { catalog, setCatalog } = useAnalysisSession();

  return (
    <div className="flex items-center gap-2xs">
      <div
        className="ui-segmented-control"
        role="radiogroup"
        aria-label="Trait catalog"
      >
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={catalog === option.value}
            onClick={() => setCatalog(option.value)}
            className={`ui-segmented-control-option ${
              catalog === option.value
                ? 'ui-segmented-control-option-active'
                : 'ui-segmented-control-option-inactive'
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>
      <InfoTooltip content="Two catalogs share the same schema and pages: one drafted by the research pipeline and approved by a curator, one written by hand. Switch to compare them." />
    </div>
  );
}

export default CatalogSwitch;
