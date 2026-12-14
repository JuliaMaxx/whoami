import type { Suggestion, SuggestionKind } from '../../types/api';
import { suggestionKey } from '../../utils/suggestions';
import Dropdown from '../Dropdown';
import InfoTooltip from '../InfoTooltip';

type Props = {
  traitName: string;
  suggestions: Suggestion[];
  ticked: Record<string, Suggestion>;
  // The effect in the form, as "rs762551 A"; an effect suggestion is not
  // ticked into the seed but fills in the form's effect block.
  effect: string;
  onEffect: (suggestion: Suggestion | null) => void;
  disabled: boolean;
  onChange: (key: string, suggestion: Suggestion | null) => void;
};

const groups: { kind: SuggestionKind; title: string; hint: string }[] = [
  {
    kind: 'effect',
    title: 'Effects',
    hint: 'Alleles a sentence ties to the trait. Read the sentence, tick one, then enter a result for each genotype above.',
  },
  {
    kind: 'marker',
    title: 'Markers',
    hint: 'rsIDs named in sentences about the trait or leading a significant GWAS row.',
  },
  {
    kind: 'paper',
    title: 'Papers to always read',
    hint: 'Papers naming a marker and the trait.',
  },
  {
    kind: 'gwas_term',
    title: 'GWAS Catalog terms',
    hint: 'Trait labels the GWAS Catalog search can use.',
  },
  {
    kind: 'phenotype_term',
    title: 'Trait phrases',
    hint: 'Tick a phrase only if it means the same direction as the trait name.',
  },
  {
    kind: 'allele_alias',
    title: 'Allele names',
    hint: 'Names papers use instead of a letter; choose the letter yourself.',
  },
];

const letters = ['A', 'C', 'G', 'T'] as const;

function SuggestionsPanel({
  traitName,
  suggestions,
  ticked,
  effect,
  onEffect,
  disabled,
  onChange,
}: Props) {
  if (suggestions.length === 0) {
    return (
      <p className="ui-item-body mt-md">
        No suggestions: the searches found no sentence that names a marker
        together with {traitName}. Add another name for the trait or a known
        rsID and discover again.
      </p>
    );
  }

  return (
    <div className="mt-md grid gap-md md:ui-scroll-area md:max-h-[36rem]">
      {groups.map((group) => {
        const items = suggestions.filter((s) => s.kind === group.kind);
        if (items.length === 0) {
          return null;
        }
        return (
          <div key={group.kind}>
            <p className="ui-eyebrow">{group.title}</p>
            <p className="ui-detail-note">{group.hint}</p>
            <ul className="mt-2xs grid gap-xs">
              {items.map((suggestion) => {
                const key = suggestionKey(suggestion);
                const isEffect = suggestion.kind === 'effect';
                const chosen = isEffect
                  ? effect === suggestion.value
                    ? suggestion
                    : undefined
                  : ticked[key];
                const letter = chosen?.letter ?? suggestion.letter ?? '';
                return (
                  <li
                    key={key}
                    className="ui-panel-subtle"
                    data-tooltip-boundary
                  >
                    <div className="flex flex-wrap items-center gap-2xs text-sm text-content">
                      <label className="flex min-w-0 flex-wrap items-center gap-2xs">
                        <input
                          type="checkbox"
                          className="ui-checkbox"
                          checked={Boolean(chosen)}
                          disabled={
                            disabled ||
                            (suggestion.kind === 'allele_alias' && !letter)
                          }
                          onChange={(event) =>
                            isEffect
                              ? onEffect(
                                  event.target.checked ? suggestion : null,
                                )
                              : onChange(
                                  key,
                                  event.target.checked
                                    ? { ...suggestion, letter: letter || null }
                                    : null,
                                )
                          }
                        />
                        <span className="font-medium">{suggestion.value}</span>
                        {suggestion.rsid && !isEffect ? (
                          <span>for {suggestion.rsid}</span>
                        ) : null}
                        {suggestion.papers > 1 ? (
                          <span className="ui-detail-note">
                            {suggestion.papers} papers
                          </span>
                        ) : null}
                      </label>
                      {suggestion.kind === 'allele_alias' ? (
                        <Dropdown
                          className="w-32"
                          ariaLabel={`Letter of ${suggestion.value}`}
                          value={letter}
                          disabled={disabled}
                          // Choosing a letter ticks the name; clearing it unticks.
                          onChange={(value) =>
                            onChange(
                              key,
                              value ? { ...suggestion, letter: value } : null,
                            )
                          }
                          options={[
                            { value: '', label: 'letter…' },
                            ...letters.map((option) => ({
                              value: option,
                              label: option,
                            })),
                          ]}
                        />
                      ) : null}
                      <InfoTooltip
                        content={
                          isEffect
                            ? 'Fill in the effect above with this marker, allele and paper; you write the results.'
                            : ['marker', 'paper', 'gwas_term'].includes(
                                  suggestion.kind,
                                )
                              ? 'Add this suggestion to its field above. Untick to remove it; save to keep the changes.'
                              : 'Add this suggestion to the seed when you save.'
                        }
                      />
                    </div>
                    {suggestion.question ? (
                      <p className="ui-detail-note">{suggestion.question}</p>
                    ) : null}
                    {suggestion.note ? (
                      <p className="text-xs leading-regular text-warning-content wrap-anywhere">
                        {suggestion.note}
                      </p>
                    ) : null}
                    <ul className="mt-2xs grid gap-4xs">
                      {(suggestion.evidence ?? []).map((evidence) => (
                        <li
                          key={`${evidence.source_id}-${evidence.sentence}`}
                          className="text-xs leading-regular text-content-subtle wrap-anywhere"
                        >
                          {/* A GWAS Catalog line is catalog data, not a quote. */}
                          {evidence.source_id.startsWith('gwas_') ? (
                            <>
                              {evidence.sentence}{' '}
                              <a
                                href={
                                  evidence.source_id === 'gwas_catalog'
                                    ? 'https://www.ebi.ac.uk/gwas/'
                                    : `https://www.ebi.ac.uk/gwas/studies/${evidence.source_id.slice(5)}`
                                }
                                target="_blank"
                                rel="noopener noreferrer"
                                className="underline"
                              >
                                {evidence.title || 'GWAS Catalog'}
                              </a>
                            </>
                          ) : (
                            <>“{evidence.sentence}”</>
                          )}{' '}
                          {evidence.source_id.startsWith(
                            'gwas_',
                          ) ? null : evidence.pmid ? (
                            <a
                              href={`https://pubmed.ncbi.nlm.nih.gov/${evidence.pmid}/`}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="underline"
                            >
                              {evidence.title || `PMID ${evidence.pmid}`}
                            </a>
                          ) : (
                            <span>{evidence.title}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

export default SuggestionsPanel;
