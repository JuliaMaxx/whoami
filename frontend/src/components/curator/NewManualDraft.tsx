import { type FormEvent, useId, useState } from 'react';

import type { TraitCategory } from '../../types/api';
import { capitalize } from '../../utils/formatLabels';
import { slugify } from '../../utils/suggestions';
import Button from '../Button';
import Dropdown from '../Dropdown';

const categories: TraitCategory[] = [
  'health',
  'nutrition',
  'appearance',
  'behavior',
];

type Props = {
  // Trait ids that already have a draft: a new draft cannot take one.
  takenIds: string[];
  isCreating: boolean;
  errorMessage: string;
  onCreate: (traitId: string, name: string, category: TraitCategory) => void;
};

// Starts an empty manual draft: the curator then writes every field in the
// editor; nothing is filled in from dbSNP or a seed.
function NewManualDraft({
  takenIds,
  isCreating,
  errorMessage,
  onCreate,
}: Props) {
  const ids = useId();
  const [name, setName] = useState('');
  // Null while the id follows the name.
  const [typedId, setTypedId] = useState<string | null>(null);
  const [category, setCategory] = useState<TraitCategory>('appearance');
  const traitId = typedId ?? (name.trim() ? slugify(name) : '');
  const taken = takenIds.includes(traitId);
  const valid = /^[a-z0-9_]+$/.test(traitId);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (name.trim() && valid && !taken && !isCreating) {
      onCreate(traitId, name.trim(), category);
    }
  }

  return (
    <form className="ui-panel" onSubmit={handleSubmit}>
      <p className="ui-eyebrow">manual draft</p>
      <h2 className="ui-section-title">New manual draft</h2>
      <p className="ui-item-body">
        A manual entry is written by hand, field by field: sources, markers,
        results, texts and limitations. Like a pipeline trait it has three
        results, one per number of copies of the allele that counts. It can be
        saved half-written; approval waits until nothing is missing.
      </p>
      <div className="mt-lg grid gap-sm md:grid-cols-2">
        <label htmlFor={`${ids}-name`} className="ui-filter-label">
          <span>Trait name</span>
          <input
            id={`${ids}-name`}
            className="ui-search-input font-normal"
            value={name}
            placeholder="e.g. Earwax Type"
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label htmlFor={`${ids}-id`} className="ui-filter-label">
          <span>Trait id (the file name)</span>
          <input
            id={`${ids}-id`}
            className="ui-search-input font-mono font-normal"
            value={traitId}
            placeholder="earwax_type"
            onChange={(event) => setTypedId(event.target.value)}
          />
        </label>
        <div className="ui-filter-label">
          <label htmlFor={`${ids}-category`}>Category</label>
          <Dropdown
            id={`${ids}-category`}
            value={category}
            onChange={setCategory}
            options={categories.map((value) => ({
              value,
              label: capitalize(value),
            }))}
          />
        </div>
      </div>
      {traitId && !valid ? (
        <p className="ui-detail-note mt-xs text-warning-content">
          An id has lowercase letters, digits and _ only.
        </p>
      ) : null}
      {taken ? (
        <p className="ui-detail-note mt-xs text-warning-content">
          A manual draft of this trait already exists: open it from the list.
        </p>
      ) : null}
      <div className="mt-md">
        <Button
          type="submit"
          disabled={!name.trim() || !valid || taken || isCreating}
        >
          {isCreating ? 'Creating…' : 'Create the draft'}
        </Button>
      </div>
      {errorMessage ? (
        <p className="ui-panel-error mt-md" role="alert">
          {errorMessage}
        </p>
      ) : null}
    </form>
  );
}

export default NewManualDraft;
