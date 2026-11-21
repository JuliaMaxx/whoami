import { useEffect, useRef, useState, type RefObject } from 'react';

import type { LivePreview } from '../../hooks/useLivePreview';
import RsidCatalogCard from '../RsidCatalogCard';
import RsidDetailView from '../RsidDetailView';
import TraitAnalysisView from '../TraitAnalysisView';
import TraitCard from '../TraitCard';
import TraitCatalogCard from '../TraitCatalogCard';
import TraitDetailView from '../TraitDetailView';

type Props = {
  // The preview of the entry as the editor holds it, unsaved edits included
  // (useLivePreview, asked for by the page).
  live: LivePreview;
  // False while nothing is loaded to preview.
  hasEntry: boolean;
  // A note line under the switch, e.g. "Follows your unsaved edits."
  note?: string;
  view: PreviewView;
  onView: (view: PreviewView) => void;
  // False when the page shows the switch elsewhere (in the sticky bar).
  showSwitch?: boolean;
  // Told the heading of the section at the top of the screen while the
  // page scrolls ('' above the first one).
  onSection?: (heading: string) => void;
};

export type PreviewView = 'trait' | 'cards' | 'analysis' | 'rsids';

const views: { value: PreviewView; label: string }[] = [
  { value: 'trait', label: 'Trait page' },
  { value: 'cards', label: 'Cards' },
  { value: 'analysis', label: 'Analysis' },
  { value: 'rsids', label: 'rsID pages' },
];

// Which public page the preview shows. In the sticky bar on the Preview tab,
// above the preview when it sits beside the editor.
export function PreviewSwitch({
  view,
  onView,
}: {
  view: PreviewView;
  onView: (view: PreviewView) => void;
}) {
  return (
    <div className="max-w-full min-w-0 overflow-x-auto">
      <div
        className="ui-segmented-control w-max"
        role="tablist"
        aria-label="Preview"
      >
        {views.map((item) => (
          <button
            key={item.value}
            type="button"
            role="tab"
            aria-selected={view === item.value}
            onClick={() => onView(item.value)}
            className={`ui-segmented-control-option shrink-0 whitespace-nowrap ${
              view === item.value
                ? 'ui-segmented-control-option-active'
                : 'ui-segmented-control-option-inactive'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// The section headings of the page on screen: the last one that has
// scrolled up under the sticky bar is the section being read.
function useSectionSpy(
  root: RefObject<HTMLDivElement | null>,
  onSection: ((heading: string) => void) | undefined,
  key: string,
) {
  useEffect(() => {
    if (!onSection) {
      return undefined;
    }
    let frame = 0;
    const update = () => {
      frame = 0;
      const headings = root.current?.querySelectorAll<HTMLElement>(
        'h2.ui-section-title, .ui-detail-title',
      );
      let current = '';
      headings?.forEach((heading) => {
        if (heading.getBoundingClientRect().top < 160) {
          current = heading.classList.contains('ui-detail-title')
            ? 'Top of the page'
            : (heading.textContent ?? '').trim();
        }
      });
      onSection(current);
    };
    const schedule = () => {
      if (!frame) {
        frame = window.requestAnimationFrame(update);
      }
    };
    schedule();
    window.addEventListener('scroll', schedule, { passive: true });
    return () => {
      window.removeEventListener('scroll', schedule);
      window.cancelAnimationFrame(frame);
      onSection('');
    };
  }, [root, onSection, key]);
}

// One chip per genotype or marker; the chosen one is shown below the row.
function Chips({
  label,
  items,
  chosen,
  onChoose,
}: {
  label: string;
  items: { key: string; label: string }[];
  chosen: string;
  onChoose: (key: string) => void;
}) {
  return (
    <div
      className="flex max-w-full gap-2xs overflow-x-auto pb-2xs"
      role="tablist"
      aria-label={label}
    >
      {items.map((item) => (
        <button
          key={item.key}
          type="button"
          role="tab"
          aria-selected={item.key === chosen}
          onClick={() => onChoose(item.key)}
          className={`shrink-0 whitespace-nowrap rounded-full border px-sm py-3xs text-sm ui-transition ${
            item.key === chosen
              ? 'border-brand-line bg-brand-soft text-content'
              : 'border-border text-content-subtle hover:border-brand-line'
          }`}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

// The public pages of the entry before approval: the trait page, every card
// it gets (trait catalog, rsID catalog, one analysis card per genotype), for
// every genotype of the primary marker (and "not in file") the analysis page
// a visitor would see, and the rsID page of each marker. Nothing links
// anywhere: a draft's pages are not served yet.
function PreviewPanel({
  live,
  hasEntry,
  note,
  view,
  onView,
  showSwitch = true,
  onSection,
}: Props) {
  const { preview, errorMessage, isLoading } = live;
  const root = useRef<HTMLDivElement>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [chosenRsid, setChosenRsid] = useState<string | null>(null);
  const results = preview?.results ?? [];
  const result =
    results.find((item) => item.key === chosen) ?? results[0] ?? null;
  const rsidPages = preview?.rsid_pages ?? [];
  const rsidPage =
    rsidPages.find((page) => page.rsid === chosenRsid) ?? rsidPages[0] ?? null;
  const rsidCards = preview?.rsid_cards ?? [];
  useSectionSpy(
    root,
    onSection,
    `${view}/${result?.key ?? ''}/${rsidPage?.rsid ?? ''}/${preview ? 1 : 0}`,
  );

  return (
    <div ref={root} className="grid min-w-0 grid-cols-1 gap-xl">
      {/* One column that may shrink: on a phone the switch scrolls sideways
          instead of widening the page. */}
      {showSwitch || note || isLoading ? (
        <div className="grid min-w-0 grid-cols-1 gap-2xs">
          <div className="flex min-w-0 flex-wrap items-center gap-sm">
            {showSwitch ? <PreviewSwitch view={view} onView={onView} /> : null}
            {isLoading ? (
              <span className="ui-detail-note" role="status">
                Updating…
              </span>
            ) : null}
          </div>
          {note ? <p className="ui-detail-note">{note}</p> : null}
        </div>
      ) : null}

      {errorMessage ? (
        <p className="ui-panel-error" role="alert">
          {errorMessage}
        </p>
      ) : null}

      {!preview ? (
        <div className="ui-empty-state" role="status">
          {hasEntry ? 'Building the preview…' : 'Nothing to preview yet.'}
        </div>
      ) : (
        <>
          {preview.problem ? (
            <p
              className="rounded-sm border border-warning-line bg-warning-soft p-md text-sm leading-regular text-warning-content wrap-anywhere"
              role="status"
            >
              {/* With results on screen the problem is about them as they
                  are (e.g. a marker the preview cannot place). */}
              {results.length > 0
                ? ''
                : view === 'analysis' || !preview.trait_detail
                  ? 'The results appear once this is done: '
                  : 'The results are not ready yet: '}
              {preview.problem}
            </p>
          ) : null}

          {view === 'trait' ? (
            preview.trait_detail ? (
              <TraitDetailView
                traitDetail={preview.trait_detail}
                titleAs="h2"
                linkMarkers={false}
              />
            ) : (
              <div className="ui-empty-state">
                The trait page appears once the draft has a marker with its
                alleles and position.
              </div>
            )
          ) : null}

          {view === 'cards' ? (
            preview.trait_summary ? (
              <>
                <div className="grid gap-2xs">
                  <p className="ui-eyebrow">trait catalog</p>
                  <div className="max-w-[36rem]">
                    <TraitCatalogCard trait={preview.trait_summary} to={null} />
                  </div>
                </div>
                {rsidCards.length > 0 ? (
                  <div className="grid gap-2xs">
                    <p className="ui-eyebrow">rsID catalog</p>
                    <div className="grid gap-md md:grid-cols-2">
                      {rsidCards.map((card) => (
                        <RsidCatalogCard
                          key={card.rsid}
                          rsid={card}
                          to={null}
                        />
                      ))}
                    </div>
                  </div>
                ) : null}
                {results.length > 0 ? (
                  <div className="grid gap-2xs">
                    <p className="ui-eyebrow">analysis page, per genotype</p>
                    <div className="grid gap-md md:grid-cols-2">
                      {results.map((item) => (
                        <div
                          key={item.key}
                          className="grid content-start gap-3xs"
                        >
                          <p className="ui-detail-note">{item.label}</p>
                          <TraitCard trait={item.card} to={null} />
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="ui-empty-state">
                The cards appear once the trait page can be built.
              </div>
            )
          ) : null}

          {view === 'analysis' ? (
            result ? (
              <>
                <Chips
                  label="Genotype"
                  items={results}
                  chosen={result.key}
                  onChoose={setChosen}
                />
                <TraitAnalysisView
                  trait={result.page.trait}
                  analysis={result.page.analysis}
                  linkMarkers={false}
                  titleAs="h2"
                />
              </>
            ) : (
              <div className="ui-empty-state">No results to show yet.</div>
            )
          ) : null}

          {view === 'rsids' ? (
            rsidPage ? (
              <>
                {rsidPages.length > 1 ? (
                  <Chips
                    label="Marker"
                    items={rsidPages.map((page) => ({
                      key: page.rsid,
                      label: page.rsid,
                    }))}
                    chosen={rsidPage.rsid}
                    onChoose={setChosenRsid}
                  />
                ) : null}
                <p className="ui-detail-note">
                  The marker&apos;s page in the rsID catalog with this entry
                  approved; other approved traits that use the marker show on it
                  too.
                </p>
                <RsidDetailView
                  detail={rsidPage}
                  titleAs="h2"
                  linkTraits={false}
                />
              </>
            ) : (
              <div className="ui-empty-state">
                The rsID pages appear once the results can be built.
              </div>
            )
          ) : null}
        </>
      )}
    </div>
  );
}

export default PreviewPanel;
