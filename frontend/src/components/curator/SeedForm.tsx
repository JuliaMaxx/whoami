import { type FormEvent, useEffect, useId, useState } from 'react';

import useRefSnp from '../../hooks/useRefSnp';
import type {
  Effect,
  ModelInfo,
  RunRecord,
  Seed,
  Suggestion,
  TraitCategory,
} from '../../types/api';
import { capitalize } from '../../utils/formatLabels';
import {
  emptySeed,
  slugify,
  splitList,
  suggestionKey,
} from '../../utils/suggestions';
import Button from '../Button';
import Dropdown from '../Dropdown';
import InfoTooltip from '../InfoTooltip';
import { firstUsableModel } from '../../utils/models';
import ModelSelect from './ModelSelect';
import { useActiveRuns } from '../../context/ActiveRunsContext';
import { localModelBusy } from '../../utils/runs';
import SuggestionsPanel from './SuggestionsPanel';

type Props = {
  // 'new': the first run of a trait starts here ("Save & run"). 'trait': the
  // Seed tab of a pipeline trait: its current seed, run again from here.
  mode: 'new' | 'trait';
  // The seed to start from (the trait's own in the Seed tab).
  initial?: Seed;
  seeds: Seed[];
  // 'new' only: the ids with a pipeline draft or pipeline catalog entry.
  // Their later runs start from their Runs tab, not from this form.
  takenIds?: string[];
  models: ModelInfo[];
  discovery: RunRecord | null;
  isBusy: boolean;
  isDrafting: boolean;
  errorMessage: string;
  onDiscover: (seed: Seed) => Promise<unknown>;
  onSave: (seed: Seed, accepted: Suggestion[]) => Promise<Seed | null>;
  // modelId '' drafts without a model (the template text); null drafts with
  // the backend's default model (the model list has not loaded).
  onDraft: (traitId: string, modelId: string | null) => void;
  // Told whenever the form gains or loses unsaved changes, so the page can
  // ask before it drops them.
  onDirtyChange?: (dirty: boolean) => void;
};

const NO_IDS: string[] = [];

const categories: TraitCategory[] = [
  'health',
  'nutrition',
  'appearance',
  'behavior',
];

const MAX_LABEL = 24;

const suggestionFields: Partial<
  Record<Suggestion['kind'], 'rsids' | 'pmids' | 'gwasTerms'>
> = { marker: 'rsids', paper: 'pmids', gwas_term: 'gwasTerms' };

type CopyKey = 'no_copies' | 'one_copy' | 'two_copies';
const copyKeys: CopyKey[] = ['no_copies', 'one_copy', 'two_copies'];
const copyWords: Record<CopyKey, string> = {
  no_copies: 'no copies',
  one_copy: 'one copy',
  two_copies: 'two copies',
};

// The fields a curator types; the rest of a saved seed (phrases, allele names,
// keywords) is kept as it is and grows through suggestions.
type Fields = {
  name: string;
  category: TraitCategory;
  synonyms: string;
  gwasTerms: string;
  rsids: string;
  pmids: string;
  // The declared effect: which allele counts and a short result per genotype.
  effectRsid: string;
  effectAllele: string;
  labels: Record<CopyKey, string>;
  headlines: Record<CopyKey, string>;
  effectPmid: string;
};

function fieldsOf(seed: Seed): Fields {
  const effect = seed.effect;
  const results = effect?.results;
  return {
    name: seed.name,
    category: seed.category,
    synonyms: (seed.synonyms ?? []).join(', '),
    gwasTerms: (seed.gwas_terms ?? []).join(', '),
    rsids: (seed.rsids ?? []).join(', '),
    pmids: (seed.pmids ?? []).join(', '),
    effectRsid: effect?.rsid ?? '',
    effectAllele: effect?.allele ?? '',
    labels: {
      no_copies: results?.no_copies.label ?? '',
      one_copy: results?.one_copy.label ?? '',
      two_copies: results?.two_copies.label ?? '',
    },
    headlines: {
      no_copies: results?.no_copies.headline ?? '',
      one_copy: results?.one_copy.headline ?? '',
      two_copies: results?.two_copies.headline ?? '',
    },
    effectPmid: effect?.pmid ?? '',
  };
}

// Compared as the backend does: spaces collapsed, case ignored.
function same(first: string, second: string) {
  const plain = (text: string) =>
    text.trim().replace(/\s+/g, ' ').toLowerCase();
  return plain(first) === plain(second);
}

// What one copy means, worked out from the results, as the backend does.
function readingOf(labels: Record<CopyKey, string>) {
  if (same(labels.one_copy, labels.two_copies)) {
    return 'one copy reads like two copies: dominant';
  }
  if (same(labels.one_copy, labels.no_copies)) {
    return 'one copy reads like no copies: recessive';
  }
  return 'one copy reads like neither: unclear, shown as uncertain';
}

// Why the effect cannot be saved yet, or '' when it can (or is empty).
function effectProblem(fields: Fields): string {
  const labels = copyKeys.map((key) => fields.labels[key].trim());
  const parts = [fields.effectRsid, fields.effectAllele, ...labels];
  if (parts.every((part) => !part) && !fields.effectPmid.trim()) {
    return '';
  }
  if (!fields.effectRsid || !fields.effectAllele) {
    return 'Pick the marker and the allele that counts.';
  }
  if (labels.some((label) => !label)) {
    return 'Enter a result for each genotype.';
  }
  const headlines = copyKeys.map((key) => fields.headlines[key]);
  if ([...labels, ...headlines].some((text) => /\d/.test(text))) {
    return 'A result and its headline have no digits.';
  }
  if (same(fields.labels.no_copies, fields.labels.two_copies)) {
    return 'No copies and two copies have the same result: the allele would change nothing.';
  }
  const pmid = fields.effectPmid.trim();
  if (pmid && !/^\d+$/.test(pmid)) {
    return 'A PMID is digits only.';
  }
  return '';
}

function effectOf(fields: Fields): Effect | null {
  if (effectProblem(fields) || !fields.effectRsid) {
    return null;
  }
  const result = (key: CopyKey) => {
    const headline = fields.headlines[key].trim();
    return headline
      ? { label: fields.labels[key].trim(), headline }
      : { label: fields.labels[key].trim() };
  };
  const pmid = fields.effectPmid.trim();
  return {
    rsid: fields.effectRsid,
    allele: fields.effectAllele as Effect['allele'],
    results: {
      no_copies: result('no_copies'),
      one_copy: result('one_copy'),
      two_copies: result('two_copies'),
    },
    ...(pmid ? { pmid } : {}),
  };
}

function SeedForm({
  mode,
  initial,
  seeds,
  takenIds = NO_IDS,
  models,
  discovery,
  isBusy,
  isDrafting,
  errorMessage,
  onDiscover,
  onSave,
  onDraft,
  onDirtyChange,
}: Props) {
  const ids = useId();
  const [base, setBase] = useState<Seed>(initial ?? emptySeed());
  const [fields, setFields] = useState<Fields>(
    fieldsOf(initial ?? emptySeed()),
  );
  const { runs } = useActiveRuns();
  const [pending, setPending] = useState<Record<string, Suggestion>>({});
  // List suggestions are stored in the editable fields, so typing and
  // checkboxes stay in sync. Other suggestions are applied when saving.
  const ticked = { ...pending };
  for (const suggestion of discovery?.suggestions ?? []) {
    const field = suggestionFields[suggestion.kind];
    if (
      field &&
      splitList(fields[field]).some((v) => same(v, suggestion.value))
    ) {
      ticked[suggestionKey(suggestion)] = suggestion;
    }
  }
  // null until the curator picks one: then the default model is shown.
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const modelId = chosenModel ?? firstUsableModel(models);
  const [savedNote, setSavedNote] = useState('');
  const refsnp = useRefSnp(fields.effectRsid);
  // A local model drafts one at a time: say why instead of failing later.
  const chosenIsLocal =
    models.find((model) => model.id === modelId)?.provider === 'ollama';
  const runBlocked = chosenIsLocal ? localModelBusy(runs, models) : '';
  // The recommended next step is orange: for a new trait Discover once it
  // has a name, then (with its suggestions on screen) saving and running.
  const discoverFirst =
    mode === 'new' && Boolean(fields.name.trim()) && !discovery;
  // In the Seed tab running again is the next step once something changed.

  const busy = isBusy || isDrafting;
  const isNew = !seeds.some((seed) => seed.trait_id === base.trait_id);
  const problem = effectProblem(fields);
  // Seeds saved without a draft (a first run that failed or was cancelled):
  // the only ones this form starts from.
  const unfinished = seeds.filter((seed) => !takenIds.includes(seed.trait_id));
  // The typed name is a trait that exists already.
  const exists =
    mode === 'new' &&
    takenIds.includes(base.trait_id || slugify(fields.name.trim()));
  // Unsaved work: a changed field or a ticked suggestion.
  const dirty =
    JSON.stringify(fields) !== JSON.stringify(fieldsOf(base)) ||
    Object.keys(pending).length > 0;
  // In the Seed tab running again is the next step once something changed.
  const runFirst =
    mode === 'new' ? !discoverFirst : dirty || Boolean(discovery);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);
  // A form that leaves the screen has nothing unsaved any more.
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);
  // The markers the effect can name: the seed's own and the ticked ones.
  const markerChoices = Array.from(
    new Set([
      ...splitList(fields.rsids).map((rsid) => rsid.toLowerCase()),
      ...Object.values(ticked)
        .filter((suggestion) => suggestion.kind === 'marker')
        .map((suggestion) => suggestion.value),
      ...(fields.effectRsid ? [fields.effectRsid] : []),
    ]),
  );
  const info = refsnp.info;
  // Letters come from dbSNP; a saved letter stays pickable while it loads.
  const letterChoices = info
    ? info.choices.map((choice) => choice.allele)
    : fields.effectAllele
      ? [fields.effectAllele]
      : [];
  const choice = info?.choices.find((c) => c.allele === fields.effectAllele);
  // The genotypes with no, one and two copies, as the backend writes them.
  const genotypes = choice?.genotypes;
  const labelsFilled = copyKeys.every((key) => fields.labels[key].trim());

  function seedFromForm(): Seed {
    const name = fields.name.trim();
    return {
      ...base,
      trait_id: base.trait_id || slugify(name),
      name,
      category: fields.category,
      synonyms: splitList(fields.synonyms),
      gwas_terms: splitList(fields.gwasTerms),
      rsids: splitList(fields.rsids).map((rsid) => rsid.toLowerCase()),
      pmids: splitList(fields.pmids),
      // An unfinished effect is no effect: Discover then offers effects.
      effect: effectOf(fields),
    };
  }

  // Ticking an effect suggestion fills in its marker, allele and paper; the
  // results stay the curator's to write. Unticking clears the whole effect.
  function applyEffect(suggestion: Suggestion | null) {
    setFields((current) =>
      suggestion
        ? {
            ...current,
            effectRsid: suggestion.rsid ?? '',
            effectAllele: suggestion.letter ?? '',
            effectPmid: suggestion.pmid ?? current.effectPmid,
          }
        : {
            ...fieldsOf({ ...emptySeed(), effect: null }),
            name: current.name,
            category: current.category,
            synonyms: current.synonyms,
            gwasTerms: current.gwasTerms,
            rsids: current.rsids,
            pmids: current.pmids,
          },
    );
  }

  function pick(traitId: string) {
    const seed = seeds.find((item) => item.trait_id === traitId) ?? emptySeed();
    setBase(seed);
    setFields(fieldsOf(seed));
    setPending({});
    setSavedNote('');
  }

  function update<K extends keyof Fields>(key: K, value: Fields[K]) {
    setFields((current) => ({ ...current, [key]: value }));
  }

  function selectSuggestion(key: string, suggestion: Suggestion | null) {
    const item = suggestion ?? ticked[key];
    const field = item && suggestionFields[item.kind];
    if (field) {
      setFields((current) => {
        const values = splitList(current[field]);
        const matches = (value: string) => same(value, item.value);
        return {
          ...current,
          [field]: (suggestion
            ? values.some(matches)
              ? values
              : [...values, item.value]
            : values.filter((value) => !matches(value))
          ).join(', '),
        };
      });
      return;
    }
    setPending((current) => {
      const next = { ...current };
      if (suggestion) next[key] = suggestion;
      else delete next[key];
      return next;
    });
  }

  function updateResult(
    field: 'labels' | 'headlines',
    key: CopyKey,
    value: string,
  ) {
    setFields((current) => ({
      ...current,
      [field]: { ...current[field], [key]: value },
    }));
  }

  async function handleDiscover(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!fields.name.trim() || busy) {
      return;
    }
    setPending({});
    setSavedNote('');
    await onDiscover(seedFromForm());
  }

  async function save(): Promise<Seed | null> {
    if (problem) {
      return null;
    }
    const saved = await onSave(seedFromForm(), Object.values(pending));
    if (saved) {
      setBase(saved);
      setFields(fieldsOf(saved));
      setPending({});
      setSavedNote(`Saved the seed of ${saved.name}.`);
    }
    return saved;
  }

  async function saveAndDiscover() {
    const saved = await save();
    if (saved) {
      await onDiscover(saved);
    }
  }

  async function saveAndDraft() {
    const saved = await save();
    if (saved) {
      onDraft(saved.trait_id, modelId);
    }
  }

  // "Discard": back to the seed as it was last saved.
  function discard() {
    setFields(fieldsOf(base));
    setPending({});
    setSavedNote('');
  }

  const declared = [
    ...(base.phenotype_terms ?? []).map((term) => `phrase "${term}"`),
    ...Object.entries(base.allele_aliases ?? {}).flatMap(([rsid, names]) =>
      Object.entries(names).map(
        ([name, letter]) => `${rsid} ${name} = ${letter}`,
      ),
    ),
  ];

  return (
    <form
      className="ui-panel"
      data-tooltip-boundary
      onSubmit={(event) => void handleDiscover(event)}
    >
      <p className="ui-eyebrow">seed</p>
      <h2 className="ui-section-title">
        {mode === 'new' ? 'New pipeline trait' : 'The seed of this trait'}
      </h2>
      <p className="ui-item-body">
        {mode === 'new'
          ? 'Name the trait, list its markers and say what each genotype means; then save and run. Discover is optional: it proposes markers, papers and wording, each with the sentence it comes from.'
          : 'The seed the next run starts from. Change it and press Save & run to run the trait again; the new run appears in the Runs tab, where each run shows the seed it used.'}
      </p>

      <div className="mt-lg grid gap-sm md:grid-cols-2">
        {mode === 'new' && unfinished.length > 0 ? (
          <label
            htmlFor={`${ids}-pick`}
            className="ui-filter-label md:col-span-2"
          >
            <span>Start from (a seed saved without a draft)</span>
            <Dropdown
              id={`${ids}-pick`}
              value={isNew ? '' : base.trait_id}
              onChange={pick}
              disabled={busy}
              options={[
                { value: '', label: 'A new trait' },
                ...unfinished.map((seed) => ({
                  value: seed.trait_id,
                  label: seed.name,
                })),
              ]}
            />
          </label>
        ) : null}
        <label htmlFor={`${ids}-name`} className="ui-filter-label">
          <span>Trait name</span>
          <input
            id={`${ids}-name`}
            className="ui-search-input font-normal"
            value={fields.name}
            onChange={(event) => update('name', event.target.value)}
            placeholder="e.g. Caffeine Processing Speed"
            disabled={busy}
          />
        </label>
        <label htmlFor={`${ids}-category`} className="ui-filter-label">
          <span>Category</span>
          <Dropdown
            id={`${ids}-category`}
            value={fields.category}
            onChange={(value) => update('category', value)}
            disabled={busy}
            options={categories.map((category) => ({
              value: category,
              label: capitalize(category),
            }))}
          />
        </label>
        <label htmlFor={`${ids}-rsids`} className="ui-filter-label">
          <span>Markers (rsIDs, comma separated)</span>
          <input
            id={`${ids}-rsids`}
            className="ui-search-input font-normal"
            value={fields.rsids}
            onChange={(event) => update('rsids', event.target.value)}
            placeholder="e.g. rs762551"
            disabled={busy}
          />
        </label>
        <label htmlFor={`${ids}-synonyms`} className="ui-filter-label">
          <span>Other names (optional; help the searches)</span>
          <input
            id={`${ids}-synonyms`}
            className="ui-search-input font-normal"
            value={fields.synonyms}
            onChange={(event) => update('synonyms', event.target.value)}
            placeholder="e.g. caffeine metabolism"
            disabled={busy}
          />
        </label>
        <label
          htmlFor={`${ids}-gwas-terms`}
          className="ui-filter-label md:col-span-2"
        >
          <span>GWAS search terms (optional, comma separated)</span>
          <input
            id={`${ids}-gwas-terms`}
            className="ui-search-input font-normal"
            value={fields.gwasTerms}
            onChange={(event) => update('gwasTerms', event.target.value)}
            placeholder="e.g. hair color, blond hair"
            disabled={busy}
          />
        </label>
        <label
          htmlFor={`${ids}-pmids`}
          className="ui-filter-label md:col-span-2"
        >
          <span>Must-read papers, PMIDs (optional)</span>
          <input
            id={`${ids}-pmids`}
            className="ui-search-input font-normal"
            value={fields.pmids}
            onChange={(event) => update('pmids', event.target.value)}
            placeholder="e.g. 16522833"
            disabled={busy}
          />
        </label>
      </div>

      <fieldset className="ui-panel-subtle mt-md">
        <legend className="ui-eyebrow">what each genotype means</legend>
        <p className="ui-detail-note">
          Pick the marker that decides and the allele that counts, then give a
          short result for each genotype ("Slow", "Fast"). Without it the draft
          only explains the markers.
        </p>
        <div className="mt-xs grid gap-sm md:grid-cols-2">
          <label htmlFor={`${ids}-effect-rsid`} className="ui-filter-label">
            <span>Deciding marker</span>
            <Dropdown
              id={`${ids}-effect-rsid`}
              value={fields.effectRsid}
              onChange={(value) => {
                update('effectRsid', value);
                update('effectAllele', '');
              }}
              disabled={busy}
              options={[
                { value: '', label: 'none' },
                ...markerChoices.map((rsid) => ({ value: rsid, label: rsid })),
              ]}
            />
          </label>
          <label htmlFor={`${ids}-effect-allele`} className="ui-filter-label">
            <span>Allele that counts</span>
            <Dropdown
              id={`${ids}-effect-allele`}
              value={fields.effectAllele}
              onChange={(value) => update('effectAllele', value)}
              disabled={busy || letterChoices.length === 0}
              options={[
                { value: '', label: 'letter…' },
                ...letterChoices.map((letter) => ({
                  value: letter,
                  label:
                    info?.reference_allele === letter
                      ? `${letter} (reference)`
                      : letter,
                })),
              ]}
            />
          </label>
        </div>
        {fields.effectRsid ? (
          <p className="ui-detail-note mt-xs wrap-anywhere" role="status">
            {refsnp.isLoading && !info
              ? `Looking up ${fields.effectRsid} in dbSNP…`
              : info
                ? `dbSNP: ${info.rsid} in ${info.gene ?? 'an intergenic region'}, alleles ${info.alleles.join('/')} (reference ${info.reference_allele}).`
                : refsnp.errorMessage
                  ? `dbSNP lookup failed: ${refsnp.errorMessage}`
                  : ''}
          </p>
        ) : null}
        {choice?.warning ? (
          <p className="mt-xs text-xs leading-regular text-warning-content wrap-anywhere">
            {choice.warning}
          </p>
        ) : null}

        <div className="mt-sm grid gap-sm md:grid-cols-3">
          {copyKeys.map((key) => (
            <div key={key} className="grid gap-2xs">
              <label
                htmlFor={`${ids}-label-${key}`}
                className="ui-filter-label"
              >
                <span>
                  {genotypes
                    ? `${genotypes[copyKeys.indexOf(key)]} (${copyWords[key]})`
                    : `${copyWords[key]} of the allele`}
                </span>
                <input
                  id={`${ids}-label-${key}`}
                  className="ui-search-input font-normal"
                  value={fields.labels[key]}
                  maxLength={MAX_LABEL}
                  onChange={(event) =>
                    updateResult('labels', key, event.target.value)
                  }
                  placeholder={
                    { no_copies: 'Slow', one_copy: 'Slow', two_copies: 'Fast' }[
                      key
                    ]
                  }
                  disabled={busy}
                />
              </label>
              <label
                htmlFor={`${ids}-headline-${key}`}
                className="ui-filter-label"
              >
                <span className="text-xs">Headline (optional)</span>
                <input
                  id={`${ids}-headline-${key}`}
                  className="ui-search-input font-normal"
                  value={fields.headlines[key]}
                  onChange={(event) =>
                    updateResult('headlines', key, event.target.value)
                  }
                  placeholder="the model writes one"
                  disabled={busy}
                />
              </label>
            </div>
          ))}
        </div>
        {labelsFilled &&
        !same(fields.labels.no_copies, fields.labels.two_copies) ? (
          <p className="ui-detail-note mt-xs">{readingOf(fields.labels)}</p>
        ) : null}

        <label htmlFor={`${ids}-effect-pmid`} className="ui-filter-label mt-sm">
          <span>
            Paper that states the effect, PMID (optional: without one the run
            picks a paper for you to check)
          </span>
          <input
            id={`${ids}-effect-pmid`}
            className="ui-search-input font-normal"
            value={fields.effectPmid}
            onChange={(event) => update('effectPmid', event.target.value)}
            placeholder="e.g. 16522833"
            disabled={busy}
          />
        </label>
        {problem ? (
          <p className="mt-xs text-xs leading-regular text-warning-content">
            {problem}
          </p>
        ) : null}
      </fieldset>

      {declared.length > 0 ? (
        <p className="ui-detail-note mt-sm">
          Already declared: {declared.join('; ')}
        </p>
      ) : null}

      <div className="mt-md flex flex-wrap items-start gap-sm">
        <div className="w-full sm:w-auto sm:min-w-[16rem]">
          <ModelSelect
            models={models}
            value={modelId ?? ''}
            onChange={setChosenModel}
            disabled={busy}
          />
        </div>
        <Button
          variant={runFirst ? 'primary' : 'secondary'}
          disabled={
            !fields.name.trim() ||
            busy ||
            exists ||
            Boolean(problem) ||
            Boolean(runBlocked)
          }
          onClick={() => void saveAndDraft()}
        >
          {isDrafting
            ? 'Running…'
            : dirty || mode === 'new'
              ? 'Save & run'
              : 'Run'}
        </Button>
        {mode === 'trait' && dirty ? (
          <>
            <Button
              variant="secondary"
              disabled={!fields.name.trim() || busy || Boolean(problem)}
              onClick={() => void save()}
            >
              Save only
            </Button>
            <Button variant="secondary" disabled={busy} onClick={discard}>
              Discard
            </Button>
          </>
        ) : null}
        <span className="inline-flex items-center gap-3xs">
          <Button
            type="submit"
            variant={discoverFirst ? 'primary' : 'secondary'}
            disabled={!fields.name.trim() || busy}
          >
            {isBusy && !discovery ? 'Discovering…' : 'Discover'}
          </Button>
          <InfoTooltip content="Optional. Searches the GWAS Catalog, Europe PMC and dbSNP for the trait and suggests markers and alleles to add to the seed. Nothing is drafted and nothing is saved until you pick suggestions and save." />
        </span>
      </div>
      {exists ? (
        <p className="ui-detail-note mt-xs text-warning-content">
          This trait exists already: open it from the list; its Runs tab starts
          new runs.
        </p>
      ) : runBlocked ? (
        <p className="ui-detail-note mt-xs">
          Save &amp; run waits: {runBlocked}.
        </p>
      ) : null}

      {isBusy ? (
        <p
          className="ui-panel-accent mt-md text-sm"
          role="status"
          aria-live="polite"
        >
          Working: the searches take a minute or two; keep this page open to see
          the suggestions.
        </p>
      ) : null}
      {isDrafting ? (
        <p
          className="ui-panel-accent mt-md text-sm"
          role="status"
          aria-live="polite"
        >
          Running: a few minutes; the indicator at the bottom of the screen
          follows it. You may close the page: the run finishes on the server.
        </p>
      ) : null}
      {errorMessage ? (
        <p className="ui-panel-error mt-md" role="alert">
          {errorMessage}
        </p>
      ) : null}
      {savedNote ? (
        <p className="ui-item-body mt-md" role="status">
          {savedNote}
        </p>
      ) : null}

      {discovery ? (
        <div className="mt-lg">
          <p className="ui-eyebrow">suggestions · run {discovery.run_id}</p>
          {discovery.error ? (
            <p className="ui-panel-error mt-sm">{discovery.error}</p>
          ) : null}
          <SuggestionsPanel
            traitName={fields.name}
            suggestions={discovery.suggestions ?? []}
            ticked={ticked}
            effect={
              fields.effectRsid && fields.effectAllele
                ? `${fields.effectRsid} ${fields.effectAllele}`
                : ''
            }
            onEffect={applyEffect}
            disabled={busy}
            onChange={selectSuggestion}
          />
          <div className="mt-md flex flex-wrap items-center gap-sm">
            <Button
              variant="secondary"
              disabled={busy || exists || Boolean(problem)}
              onClick={() => void saveAndDiscover()}
            >
              Save & discover again
            </Button>
          </div>
          <p className="ui-detail-note mt-xs">
            {Object.keys(ticked).length} ticked. Save &amp; discover again after
            adding markers: phrases, allele names and effects come from
            sentences about them.
          </p>
        </div>
      ) : null}
    </form>
  );
}

export default SeedForm;
