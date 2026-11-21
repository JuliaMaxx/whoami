import { useEffect, useId, useState } from 'react';
import { useBlocker } from 'react-router-dom';

import Button from '../components/Button';
import StatPill from '../components/StatPill';
import TraitDetailView from '../components/TraitDetailView';
import ApproveBar, {
  type ApproveChoice,
} from '../components/curator/ApproveBar';
import EntryEditor from '../components/curator/EntryEditor';
import EntryEvidencePanel from '../components/curator/EntryEvidence';
import EntryList from '../components/curator/EntryList';
import EntryStateBadge from '../components/curator/EntryStateBadge';
import ResearchForm from '../components/curator/ResearchForm';
import RunsPanel from '../components/curator/RunsPanel';
import SeedForm from '../components/curator/SeedForm';
import useCuratorEntries from '../hooks/useCuratorEntries';
import useCuratorEntry, { type EntryRef } from '../hooks/useCuratorEntry';
import useCuratorModels from '../hooks/useCuratorModels';
import useCuratorResearch from '../hooks/useCuratorResearch';
import useCuratorSeed from '../hooks/useCuratorSeed';
import useCuratorStatus from '../hooks/useCuratorStatus';
import {
  approveCuratorEntry,
  isEntryChangedError,
} from '../services/curatorApi';
import type {
  ApproveResponse,
  CatalogName,
  CuratorStatus,
  EntrySummary,
  ResearchRequest,
} from '../types/api';
import { formatCatalogLabel } from '../utils/formatLabels';

type Tab = 'preview' | 'edit' | 'evidence' | 'runs';

const tabs: { value: Tab; label: string }[] = [
  { value: 'preview', label: 'Preview' },
  { value: 'edit', label: 'Edit' },
  { value: 'evidence', label: 'Evidence' },
  { value: 'runs', label: 'Runs' },
];

type Approval = {
  isApproving: boolean;
  result: ApproveResponse | null;
  errorMessage: string;
  // Refused because the file on disk is not the version on the page.
  isStale: boolean;
};

const idleApproval: Approval = {
  isApproving: false,
  result: null,
  errorMessage: '',
  isStale: false,
};

const DISCARD_PROMPT = 'Discard the unsaved edits?';

// Unsaved edits survive neither a reload or closed tab (beforeunload) nor a
// link to another page of the app (the router blocker); both ask first.
function useLeaveGuard(isDirty: boolean) {
  useEffect(() => {
    if (!isDirty) {
      return undefined;
    }

    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [isDirty]);

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      isDirty && currentLocation.pathname !== nextLocation.pathname,
  );

  useEffect(() => {
    if (blocker.state !== 'blocked') {
      return;
    }

    if (window.confirm(`You are leaving the curator. ${DISCARD_PROMPT}`)) {
      blocker.proceed();
    } else {
      blocker.reset();
    }
  }, [blocker]);
}

function catalogOf(summary: EntrySummary): CatalogName {
  if (summary.location !== 'drafts') {
    return summary.location;
  }
  return summary.method ?? 'pipeline';
}

function CuratorWorkbench({
  status,
  onChanged,
}: {
  status: CuratorStatus;
  onChanged: () => void;
}) {
  const entries = useCuratorEntries();
  const research = useCuratorResearch();
  const models = useCuratorModels();
  const seed = useCuratorSeed();
  const [selected, setSelected] = useState<EntryRef | null>(null);
  const [tab, setTab] = useState<Tab>('preview');
  const [approval, setApproval] = useState<Approval>(idleApproval);
  const entry = useCuratorEntry(selected);
  const detail = entry.detail;
  const tabIdPrefix = useId();
  useLeaveGuard(entry.isDirty);

  // Every way of leaving the open entry asks first when it has unsaved edits.
  function selectEntry(summary: EntrySummary) {
    if (entry.isDirty && !window.confirm(DISCARD_PROMPT)) {
      return false;
    }

    setApproval(idleApproval);
    setSelected({ location: summary.location, traitId: summary.trait_id });
    return true;
  }

  // After a refused save or approval: show the version now on disk.
  function reloadEntry() {
    if (
      entry.isDirty &&
      !window.confirm(
        `Reloading shows the file as it is now. ${DISCARD_PROMPT}`,
      )
    ) {
      return;
    }

    setApproval(idleApproval);
    void entry.reload();
    void entries.reload();
  }

  function refreshLists() {
    void entries.reload();
    onChanged();
  }

  async function handleSave() {
    const saved = await entry.save();
    if (saved) {
      refreshLists();
    }
  }

  async function handleApprove(request: ApproveChoice) {
    if (!detail) {
      return;
    }

    // The loaded entry, not the selection: they differ while another loads.
    const source = detail.summary;
    const catalog = request.catalog ?? catalogOf(source);
    const replaces =
      source.location !== catalog &&
      entries.entries.some(
        (item) =>
          item.location === catalog && item.trait_id === source.trait_id,
      );
    if (
      replaces &&
      !window.confirm(
        `The ${catalog} catalog already has ${source.trait_id}. Replace that approved file with this entry?`,
      )
    ) {
      return;
    }

    setApproval({ ...idleApproval, isApproving: true });

    try {
      // The hash of the version on the page: the backend refuses the approval
      // when the file on disk is no longer that version.
      const result = await approveCuratorEntry(
        source.location,
        source.trait_id,
        {
          ...request,
          overwrite: replaces,
          expected_sha256: detail.content_sha256,
        },
      );
      refreshLists();
      // A draft moves into the catalog folder on approval, so follow it there;
      // an entry approved in place is reloaded to show its new state.
      if (
        result.summary.location === source.location &&
        result.summary.trait_id === source.trait_id
      ) {
        setApproval({ ...idleApproval, result });
        void entry.reload();
      } else if (selectEntry(result.summary)) {
        setApproval({ ...idleApproval, result });
      } else {
        setApproval(idleApproval);
      }
    } catch (error) {
      setApproval({
        isApproving: false,
        result: null,
        errorMessage:
          error instanceof Error
            ? error.message
            : 'The entry could not be approved.',
        isStale: isEntryChangedError(error),
      });
    }
  }

  async function handleResearch(request: ResearchRequest) {
    const result = await research.run(request);
    refreshLists();

    if (result?.draft && selectEntry(result.draft)) {
      setTab('preview');
    }
  }

  const hasErrors =
    detail?.checks.some((check) => check.level === 'error') ?? false;
  const skippedFiles = status.catalogs.flatMap((catalog) =>
    Object.entries(catalog.skipped).map(
      ([file, reason]) => `${catalog.name}: ${file} (${reason})`,
    ),
  );

  return (
    <div className="ui-page-stack">
      <section className="ui-panel-gradient">
        <p className="ui-eyebrow">curator</p>
        <h1 className="ui-detail-title mb-lg">
          Review, edit and approve trait entries.
        </h1>
        <p className="ui-detail-lede">
          Drafts come from the research pipeline. Check the public preview, fix
          the wording, read the evidence behind it, then approve the entry into
          a catalog; the public pages serve it right away.
        </p>
        <div className="ui-pill-collection">
          <StatPill
            label="Drafts"
            value={String(status.drafts)}
            tone="accent"
            tooltip="Draft files waiting for review."
          />
          {status.catalogs.map((catalog) => (
            <StatPill
              key={catalog.name}
              label={`${formatCatalogLabel(catalog.name)} catalog`}
              value={`${catalog.approved} approved`}
              tooltip="Entries this catalog serves right now."
            />
          ))}
          <StatPill
            label="Model"
            value={status.llm_model}
            tooltip={`Default model of the research pipeline, at ${status.llm_base_url}.`}
          />
        </div>
        {skippedFiles.length > 0 ? (
          <ul className="mt-md grid gap-4xs">
            {skippedFiles.map((line) => (
              <li
                key={line}
                className="text-xs leading-regular text-warning-content break-words"
              >
                Skipped by the catalog loader: {line}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <SeedForm
        seeds={seed.seeds}
        models={models.models}
        discovery={seed.discovery}
        isBusy={seed.isBusy}
        isDrafting={research.isRunning}
        errorMessage={seed.errorMessage}
        onDiscover={seed.discover}
        onSave={seed.save}
        onDraft={(traitId, modelId, overwrite) =>
          void handleResearch({
            trait: traitId,
            use_llm: modelId !== '',
            model_id: modelId || null, // null: the backend's default
            overwrite,
            limit: 20,
          })
        }
      />

      <div className="grid grid-cols-1 items-start gap-xl lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <div className="grid min-w-0 grid-cols-1 gap-xl">
          <EntryList
            entries={entries.entries}
            selected={selected}
            isLoading={entries.isLoading}
            errorMessage={entries.errorMessage}
            onSelect={selectEntry}
            onReload={() => void entries.reload()}
          />
          <ResearchForm
            status={status}
            models={models.models}
            isRunning={research.isRunning}
            result={research.result}
            errorMessage={research.errorMessage}
            onRun={(request) => void handleResearch(request)}
          />
        </div>

        <div className="grid min-w-0 grid-cols-1 gap-xl">
          {!selected ? (
            <div className="ui-empty-state">
              Pick an entry on the left to preview, edit and approve it.
            </div>
          ) : entry.errorMessage ? (
            <div className="ui-panel-error flex flex-wrap items-center justify-between gap-sm">
              <p>{entry.errorMessage}</p>
              <Button onClick={() => void entry.reload()}>Retry</Button>
            </div>
          ) : !detail || !entry.draft ? (
            <div className="ui-empty-state" role="status">
              Loading entry...
            </div>
          ) : (
            <>
              <section className="ui-panel">
                <div className="flex flex-wrap items-start justify-between gap-sm">
                  <div className="min-w-0">
                    <p className="ui-eyebrow">
                      {detail.summary.location} / {detail.summary.trait_id}
                    </p>
                    <h2 className="ui-section-title">{detail.summary.name}</h2>
                    <p className="ui-detail-note mt-2xs">
                      {detail.summary.method} · errors {detail.summary.errors} ·
                      warnings {detail.summary.warnings}
                      {detail.summary.reviewer
                        ? ` · reviewed by ${detail.summary.reviewer}`
                        : ''}
                      {detail.summary.run_id
                        ? ` · run ${detail.summary.run_id}`
                        : ''}
                    </p>
                    <p className="ui-detail-note">
                      content sha256 {detail.content_sha256.slice(0, 12)}
                    </p>
                  </div>
                  <EntryStateBadge state={detail.summary.state} />
                </div>
                {detail.summary.state === 'edited' ? (
                  <p
                    className="mt-md rounded-sm border border-warning-line bg-warning-soft p-md text-sm leading-regular text-warning-content"
                    role="alert"
                  >
                    This approved file was changed after its approval (saved
                    here or edited on disk), so its hash no longer matches and
                    the catalog does not serve it. Review it and approve it
                    again.
                  </p>
                ) : null}
              </section>

              {entry.isStale || approval.isStale ? (
                <div
                  className="ui-panel-error flex flex-wrap items-center justify-between gap-sm"
                  role="alert"
                >
                  <p>
                    The file changed on disk since you opened it, so it was not{' '}
                    {entry.isStale ? 'saved' : 'approved'}. Reload it to review
                    the version on disk
                    {entry.isDirty ? '; your unsaved edits will be lost' : ''}.
                  </p>
                  <Button onClick={reloadEntry}>Reload entry</Button>
                </div>
              ) : null}

              <ApproveBar
                key={`${detail.summary.location}/${detail.summary.trait_id}`}
                defaultCatalog={catalogOf(detail.summary)}
                hasErrors={hasErrors}
                isDirty={entry.isDirty}
                isApproving={approval.isApproving}
                result={approval.result}
                errorMessage={approval.errorMessage}
                onApprove={(request) => void handleApprove(request)}
              />

              <div
                className="ui-segmented-control justify-self-start"
                role="tablist"
                aria-label="Entry views"
              >
                {tabs.map((item) => (
                  <button
                    key={item.value}
                    id={`${tabIdPrefix}-tab-${item.value}`}
                    type="button"
                    role="tab"
                    aria-selected={tab === item.value}
                    aria-controls={`${tabIdPrefix}-panel`}
                    onClick={() => setTab(item.value)}
                    className={`ui-segmented-control-option ${
                      tab === item.value
                        ? 'ui-segmented-control-option-active'
                        : 'ui-segmented-control-option-inactive'
                    }`}
                  >
                    {item.label}
                    {item.value === 'edit' && entry.isDirty ? ' *' : ''}
                  </button>
                ))}
              </div>

              <div
                id={`${tabIdPrefix}-panel`}
                role="tabpanel"
                aria-labelledby={`${tabIdPrefix}-tab-${tab}`}
                className="grid min-w-0 grid-cols-1 gap-xl"
              >
                {tab === 'preview' ? (
                  <>
                    <p className="ui-detail-note">
                      The public trait page as it will look once this entry is
                      approved. It shows the saved file; unsaved edits are not
                      in it yet.
                    </p>
                    <TraitDetailView
                      key={`${detail.summary.location}/${detail.summary.trait_id}`}
                      traitDetail={detail.preview}
                      titleAs="h2"
                    />
                  </>
                ) : null}

                {tab === 'edit' ? (
                  <EntryEditor
                    key={`${detail.summary.location}/${detail.summary.trait_id}/${detail.content_sha256}`}
                    entry={entry.draft}
                    isDirty={entry.isDirty}
                    isSaving={entry.isSaving}
                    saveErrors={entry.saveErrors}
                    onChange={entry.updateDraft}
                    onSave={() => void handleSave()}
                  />
                ) : null}

                {tab === 'evidence' ? (
                  <EntryEvidencePanel
                    checks={detail.checks}
                    evidence={detail.entry.evidence}
                  />
                ) : null}

                {tab === 'runs' ? (
                  <RunsPanel
                    traitId={detail.summary.trait_id}
                    models={models.models}
                    onRedrafted={() => {
                      refreshLists();
                      models.reload(); // its drafting time changed
                    }}
                    onAdopted={() => {
                      // The open file is the trait's draft only in drafts/;
                      // reloadEntry asks before it drops unsaved edits.
                      if (detail.summary.location === 'drafts') {
                        reloadEntry();
                      } else {
                        refreshLists();
                      }
                    }}
                  />
                ) : null}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function CuratorPage() {
  const { status, availability, errorMessage, retry, refresh } =
    useCuratorStatus();

  if (availability === 'loading') {
    return (
      <div className="ui-empty-state">
        Checking whether the curator is on...
      </div>
    );
  }

  if (availability === 'off') {
    return (
      <section className="ui-panel-gradient">
        <p className="ui-eyebrow">curator</p>
        <h1 className="ui-detail-title">The curator is off.</h1>
        <p className="ui-detail-lede">
          The backend only mounts the curator routes when it starts with{' '}
          <code className="font-mono text-sm text-content-accent">
            WHOAMI_CURATOR=1
          </code>{' '}
          in its environment. Set it, restart the backend and reload this page.
        </p>
      </section>
    );
  }

  if (availability === 'error' || !status) {
    return (
      <div className="ui-panel-error flex flex-wrap items-center justify-between gap-sm">
        <p>{errorMessage || 'The curator status could not be loaded.'}</p>
        <Button onClick={() => void retry()}>Retry</Button>
      </div>
    );
  }

  return <CuratorWorkbench status={status} onChanged={() => void refresh()} />;
}

export default CuratorPage;
