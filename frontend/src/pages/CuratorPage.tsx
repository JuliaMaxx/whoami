import { useEffect, useId, useRef, useState } from 'react';
import { useBlocker, useSearchParams } from 'react-router-dom';

import Button from '../components/Button';
import Checkbox from '../components/Checkbox';
import StatPill from '../components/StatPill';
import ActionBar from '../components/curator/ActionBar';
import EntryEditor from '../components/curator/EntryEditor';
import EntryEvidencePanel, {
  type ShownEvidence,
} from '../components/curator/EntryEvidence';
import EntryList from '../components/curator/EntryList';
import EvidenceModal from '../components/curator/EvidenceModal';
import EntryStateBadge from '../components/curator/EntryStateBadge';
import ManualEditor from '../components/curator/ManualEditor';
import NewManualDraft from '../components/curator/NewManualDraft';
import PreviewPanel, {
  PreviewSwitch,
  type PreviewView,
} from '../components/curator/PreviewPanel';
import RunsPanel from '../components/curator/RunsPanel';
import SeedForm from '../components/curator/SeedForm';
import WorkBar from '../components/curator/WorkBar';
import { useActiveRuns } from '../context/ActiveRunsContext';
import { useConfirm } from '../context/ConfirmContext';
import {
  EvidenceJumpContext,
  SavedVersionContext,
} from '../context/FieldLinksContext';
import useCuratorEntries from '../hooks/useCuratorEntries';
import useCuratorEntry, { type EntryRef } from '../hooks/useCuratorEntry';
import useCuratorModels from '../hooks/useCuratorModels';
import useCuratorSeed from '../hooks/useCuratorSeed';
import useCuratorStatus from '../hooks/useCuratorStatus';
import useLivePreview from '../hooks/useLivePreview';
import {
  approveCuratorEntry,
  createManualDraft,
  deleteDraft,
  fetchCuratorRuns,
  isEntryChangedError,
  runCuratorResearch,
  takeFirstPass,
} from '../services/curatorApi';
import type {
  ApproveResponse,
  CatalogName,
  CuratorStatus,
  EntrySummary,
  PreviewRequest,
  RunSummary,
  TraitCategory,
} from '../types/api';
import { formatCatalogLabel } from '../utils/formatLabels';
import { modelLabel } from '../utils/models';
import { countOf, plainDate, projectPath } from '../utils/runs';
import { withoutFinding, withPlace } from '../utils/entryFields';
import { scrollToEvidence } from '../utils/evidence';
import { useMediaQuery } from '../utils/screen';

type Tab = 'preview' | 'edit' | 'seed' | 'evidence' | 'runs';

const tabLabels: Record<Tab, string> = {
  preview: 'Preview',
  edit: 'Edit',
  seed: 'Seed',
  evidence: 'Evidence',
  runs: 'Runs',
};

// What the workspace on the right shows.
type Mode = 'entry' | 'new-pipeline' | 'new-manual';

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
const DISCARD_SEED_PROMPT = 'Discard the unsaved seed changes?';

function message(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

// Unsaved edits survive neither a reload or closed tab (beforeunload) nor a
// link to another page of the app (the router blocker); both ask first.
function useLeaveGuard(isDirty: boolean) {
  const ask = useConfirm();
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

    void ask({
      title: 'Leave the curator?',
      message: 'Your unsaved edits are lost.',
      confirmLabel: 'Leave',
      cancelLabel: 'Stay',
      danger: true,
    }).then((leave) => (leave ? blocker.proceed?.() : blocker.reset?.()));
  }, [blocker, ask]);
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
  const models = useCuratorModels();
  const seed = useCuratorSeed();
  const activeRuns = useActiveRuns();
  const [selected, setSelected] = useState<EntryRef | null>(null);
  const [mode, setMode] = useState<Mode>('entry');
  const [tab, setTab] = useState<Tab>('preview');
  const [sideBySide, setSideBySide] = useState(false);
  // Two columns need a wide screen: below it the choice is kept but unused.
  const isXl = useMediaQuery('(min-width: 1280px)');
  const besides = sideBySide && isXl;
  const [previewView, setPreviewView] = useState<PreviewView>('trait');
  // A source or finding to bring into view once the Evidence tab is shown.
  const [evidenceTarget, setEvidenceTarget] = useState<string | null>(null);
  // A source or finding shown over the editor or the preview.
  const [evidenceShown, setEvidenceShown] = useState<string | null>(null);
  const [approval, setApproval] = useState<Approval>(idleApproval);
  const [notice, setNotice] = useState('');
  // Each new form or opened entry gets a number: a "New manual draft" or a
  // first run reports back to the form that started it, not to another.
  const [formId, setFormId] = useState(0);
  const formRef = useRef(0);
  const [creating, setCreating] = useState({
    formId: -1,
    isBusy: false,
    error: '',
  });
  const [firstRun, setFirstRun] = useState({
    formId: -1,
    isBusy: false,
    error: '',
  });
  const [firstPass, setFirstPass] = useState({
    isTaking: false,
    message: '',
    taken: false, // taken just now, on this page
  });
  // The run that wrote the open pipeline draft, for the header.
  const [draftRun, setDraftRun] = useState<RunSummary | null>(null);
  // Unsaved changes in the seed form on screen (the Seed tab or a new trait).
  const [seedDirty, setSeedDirty] = useState(false);
  // A run started from the Seed tab, while it goes.
  const [seedRun, setSeedRun] = useState(false);
  const entry = useCuratorEntry(selected);
  const ask = useConfirm();
  const detail = entry.detail;
  const isManual = Boolean(entry.manual);
  const tabIdPrefix = useId();
  const workspaceRef = useRef<HTMLDivElement>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const hasUnsaved = entry.isDirty || seedDirty;
  useLeaveGuard(hasUnsaved);

  const tabs: Tab[] = isManual
    ? ['preview', 'edit', 'evidence']
    : ['preview', 'edit', 'seed', 'evidence', 'runs'];
  const shownTab = tabs.includes(tab) ? tab : 'preview';

  // The editor's version, unsaved edits included, for the preview and the
  // manual draft's list of what is missing. Asked for once here and passed
  // down; a pipeline entry only while its preview is on screen.
  const previewRequest: PreviewRequest | null = entry.manual
    ? { draft: entry.manual }
    : entry.draft
      ? { entry: entry.draft }
      : null;
  const previewShown =
    shownTab === 'preview' || (shownTab === 'edit' && besides);
  const live = useLivePreview(
    isManual || previewShown ? previewRequest : null,
    detail
      ? `${detail.summary.location}/${detail.summary.method}/${detail.summary.trait_id}`
      : '',
  );
  const missing = isManual
    ? (live.preview?.missing ?? detail?.missing ?? [])
    : [];

  function scrollToWorkspace() {
    // On a phone the list sits above: bring the workspace up.
    // After the list has folded, so the position is the final one.
    if (!window.matchMedia('(min-width: 1024px)').matches) {
      window.setTimeout(
        () => workspaceRef.current?.scrollIntoView({ block: 'start' }),
        80,
      );
    }
  }

  // Every way of leaving the open entry or form asks first when it has
  // unsaved edits.
  async function leaveEntry() {
    return (
      !hasUnsaved ||
      ask({
        title: DISCARD_PROMPT,
        message: 'They are not saved anywhere.',
        confirmLabel: 'Discard',
        cancelLabel: 'Keep editing',
        danger: true,
      })
    );
  }

  // The seed form lives in its tab only: leaving the tab drops its changes.
  async function changeTab(next: Tab) {
    if (
      shownTab === 'seed' &&
      next !== 'seed' &&
      seedDirty &&
      !(await ask({
        title: DISCARD_SEED_PROMPT,
        confirmLabel: 'Discard',
        cancelLabel: 'Keep editing',
        danger: true,
      }))
    ) {
      return;
    }
    setTab(next);
  }

  // A finding or source named somewhere (a link, a chip, a warning): its row
  // in the Evidence tab.
  // Over the page while editing or previewing, so the review goes on where
  // it was; in the Evidence tab its row scrolls into view.
  function showEvidence(id: string) {
    if (shownTab === 'evidence') {
      scrollToEvidence(id);
    } else {
      setEvidenceShown(id);
    }
  }

  function openEvidenceTab(id: string) {
    setEvidenceShown(null);
    void changeTab('evidence');
    setEvidenceTarget(id);
  }

  useEffect(() => {
    if (shownTab !== 'evidence' || !evidenceTarget) {
      return undefined;
    }
    const frame = window.requestAnimationFrame(() => {
      scrollToEvidence(evidenceTarget);
      setEvidenceTarget(null);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [shownTab, evidenceTarget]);

  // "Discard": back to the saved file. The reload starts the editor afresh.
  async function discardEdits() {
    const yes = await ask({
      title: DISCARD_PROMPT,
      message: 'The entry goes back to the saved file.',
      confirmLabel: 'Discard',
      danger: true,
    });
    if (yes) {
      setApproval(idleApproval);
      void entry.reload();
    }
  }

  // A new form or entry on screen: what the previous one was doing (a
  // discovery, a run's error, a notice) no longer shows.
  function nextForm() {
    formRef.current += 1;
    setFormId(formRef.current);
    seed.clear();
    setNotice('');
  }

  function open(ref: EntryRef, nextTab?: Tab) {
    nextForm();
    setApproval(idleApproval);
    setFirstPass({ isTaking: false, message: '', taken: false });
    setMode('entry');
    setSelected(ref);
    if (nextTab) {
      setTab(nextTab);
    }
    scrollToWorkspace();
  }

  async function selectEntry(summary: EntrySummary) {
    if (!(await leaveEntry())) {
      return false;
    }
    open({
      location: summary.location,
      traitId: summary.trait_id,
      method: summary.method,
    });
    return true;
  }

  async function startNew(next: Mode) {
    if (!(await leaveEntry())) {
      return;
    }
    nextForm();
    setSelected(null);
    setMode(next);
    scrollToWorkspace();
  }

  // After a refused save or approval: show the version now on disk.
  async function reloadEntry() {
    if (
      entry.isDirty &&
      !(await ask({
        title: 'Reload the entry?',
        message: `It shows the file as it is now. ${DISCARD_PROMPT}`,
        confirmLabel: 'Reload',
        danger: true,
      }))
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

  // The page as it is now, for the effects below: they run on their own
  // triggers only, never because a callback or a flag was re-created.
  const latest = useRef({ isDirty: hasUnsaved, open, refreshLists, ask });
  useEffect(() => {
    latest.current = { isDirty: hasUnsaved, open, refreshLists, ask };
  });

  // Run notifications target the pipeline counterpart, even when the trait
  // also has a manual draft. Other entry links keep their default selection.
  const openId = searchParams.get('open');
  const openMethod = searchParams.get('method');
  const openTab = searchParams.get('tab') === 'runs' ? 'runs' : undefined;
  useEffect(() => {
    if (!openId || entries.isLoading) {
      return;
    }
    const matches = entries.entries.filter(
      (item) =>
        item.trait_id === openId &&
        (openMethod !== 'pipeline' ||
          item.location === 'pipeline' ||
          (item.location === 'drafts' && item.method === 'pipeline')),
    );
    const found =
      matches.find((item) => item.location === 'drafts') ?? matches[0];
    setSearchParams({}, { replace: true });
    if (!found) {
      if (openMethod === 'pipeline') {
        setNotice('No pipeline entry exists yet for this trait.');
      }
      return;
    }
    const go = () =>
      latest.current.open(
        {
          location: found.location,
          traitId: found.trait_id,
          method: found.method,
        },
        openTab,
      );
    if (!latest.current.isDirty) {
      go();
    } else {
      void latest.current
        .ask({
          title: DISCARD_PROMPT,
          confirmLabel: 'Discard',
          cancelLabel: 'Keep editing',
          danger: true,
        })
        .then((yes) => yes && go());
    }
  }, [
    openId,
    openMethod,
    openTab,
    entries.isLoading,
    entries.entries,
    setSearchParams,
  ]);

  // A run ended somewhere: its draft may be new or replaced.
  const { endedCount } = activeRuns;
  const seenEnded = useRef(endedCount);
  useEffect(() => {
    if (endedCount > seenEnded.current) {
      latest.current.refreshLists();
    }
    seenEnded.current = endedCount;
  }, [endedCount]);

  // The run that wrote a pipeline draft (its start and model), for the header.
  const traitId = detail?.summary.trait_id;
  const runId = detail?.summary.run_id;
  useEffect(() => {
    if (!traitId || !runId) {
      return undefined;
    }
    const controller = new AbortController();
    fetchCuratorRuns(traitId, controller.signal)
      .then((runs) =>
        setDraftRun(runs.find((item) => item.run_id === runId) ?? null),
      )
      .catch(() => undefined);
    return () => controller.abort();
  }, [traitId, runId]);

  async function handleSave() {
    const saved = await entry.save();
    if (saved) {
      refreshLists();
    }
  }

  async function handleApprove(reviewer: string, force: boolean) {
    if (!detail) {
      return;
    }
    // The loaded entry, not the selection: they differ while another loads.
    const source = detail.summary;
    const catalog = catalogOf(source);
    const replaces =
      source.location !== catalog &&
      entries.entries.some(
        (item) =>
          item.location === catalog && item.trait_id === source.trait_id,
      );
    if (
      replaces &&
      !(await ask({
        title: `Replace the approved ${source.trait_id}?`,
        message: `The ${catalog} catalog already has it. Approving puts this entry in its place.`,
        confirmLabel: 'Replace it',
        danger: true,
      }))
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
          reviewer,
          force,
          overwrite: replaces,
          expected_sha256: detail.content_sha256,
        },
        source.method,
      );
      refreshLists();
      // A draft moves into the catalog folder on approval, so follow it there;
      // an entry approved in place is reloaded to show its new state.
      if (
        result.summary.location === source.location &&
        result.summary.trait_id === source.trait_id
      ) {
        void entry.reload();
      } else {
        setSelected({
          location: result.summary.location,
          traitId: result.summary.trait_id,
          method: result.summary.method,
        });
      }
      setApproval({ ...idleApproval, result });
    } catch (error) {
      setApproval({
        isApproving: false,
        result: null,
        errorMessage: message(error, 'The entry could not be approved.'),
        isStale: isEntryChangedError(error),
      });
    }
  }

  // The open draft, or one whose file does not load (`broken`, from the
  // list: its hash is that of the file's bytes).
  async function handleDelete(target: EntrySummary, sha256: string) {
    const { trait_id: id, name } = target;
    const broken = !detail;
    const yes = await ask({
      title: `Delete the draft of “${name}”?`,
      message: `The ${target.method ?? ''} draft is removed for good; there is no trash folder.${
        entry.isDirty ? ' Your unsaved edits go with it.' : ''
      }`,
      confirmLabel: 'Delete draft',
      danger: true,
    });
    if (!yes) {
      return;
    }
    try {
      await deleteDraft(id, sha256, target.method);
      setSelected(null);
      setNotice(`The draft of ${name} was deleted.`);
      refreshLists();
    } catch (error) {
      const text = message(error, 'The draft could not be deleted.');
      if (broken) {
        setNotice(text);
      } else {
        setApproval({
          ...idleApproval,
          errorMessage: text,
          isStale: isEntryChangedError(error),
        });
      }
    }
  }

  async function handleFirstPass() {
    if (!detail) {
      return;
    }
    setFirstPass({ isTaking: true, message: '', taken: false });
    try {
      const result = await takeFirstPass(detail.summary.trait_id);
      setFirstPass({
        isTaking: false,
        message: `First pass saved: ${projectPath(result.path)}`,
        taken: true,
      });
    } catch (error) {
      setFirstPass({
        isTaking: false,
        message: message(error, 'The first pass could not be taken.'),
        taken: false,
      });
    }
  }

  async function handleCreateManual(
    id: string,
    name: string,
    category: TraitCategory,
  ) {
    const form = formRef.current;
    setCreating({ formId: form, isBusy: true, error: '' });
    try {
      await createManualDraft({ trait_id: id, name, category });
      refreshLists();
      setCreating({ formId: form, isBusy: false, error: '' });
      if (formRef.current === form) {
        open({ location: 'drafts', traitId: id, method: 'manual' }, 'edit');
      }
    } catch (error) {
      setCreating({
        formId: form,
        isBusy: false,
        error: message(error, 'The draft could not be created.'),
      });
    }
  }

  // The first run of a new pipeline trait; later runs start from Runs. It
  // takes minutes: its draft opens only if this form is still on screen.
  async function handleFirstRun(id: string, modelId: string | null) {
    const form = formRef.current;
    const report = (error: string) =>
      setFirstRun({ formId: form, isBusy: false, error });
    setFirstRun({ formId: form, isBusy: true, error: '' });
    const started = runCuratorResearch({
      trait: id,
      use_llm: modelId !== '',
      model_id: modelId || null, // null: the backend's default
      overwrite: false, // a new trait has no draft to replace
      limit: 20,
    });
    activeRuns.refresh();
    try {
      const result = await started;
      latest.current.refreshLists();
      if (result.draft) {
        report('');
        if (formRef.current === form) {
          latest.current.open({
            location: 'drafts',
            traitId: result.draft.trait_id,
            method: 'pipeline',
          });
        }
      } else {
        report(result.run.error ?? result.message ?? 'No draft was written.');
      }
    } catch (error) {
      report(message(error, 'The run failed.'));
    }
  }

  // "Save & run" in the Seed tab: the new run shows in the Runs tab, where
  // "Use this draft" makes it the trait's draft.
  async function handleSeedRun(id: string, modelId: string | null) {
    setSeedRun(true);
    setTab('runs');
    const started = runCuratorResearch({
      trait: id,
      use_llm: modelId !== '',
      model_id: modelId || null,
      overwrite: false,
      limit: 20,
    });
    activeRuns.refresh();
    try {
      const result = await started;
      latest.current.refreshLists();
      setNotice(
        result.run.error
          ? `The run failed: ${result.run.error}`
          : 'The run is done: compare it in the Runs tab and "Use this draft" to make it the trait\'s draft.',
      );
    } catch (error) {
      setNotice(message(error, 'The run failed.'));
    } finally {
      setSeedRun(false);
    }
  }

  const errorCount =
    detail?.checks.filter((check) => check.level === 'error').length ?? 0;
  const skippedFiles = status.catalogs.flatMap((catalog) =>
    Object.entries(catalog.skipped).map(
      ([file, reason]) => `${catalog.name}: ${file} (${reason})`,
    ),
  );
  const savedSeed =
    detail &&
    (seed.seeds.find((item) => item.trait_id === detail.summary.trait_id) ?? {
      trait_id: detail.summary.trait_id,
      name: detail.summary.name,
      category: detail.summary.category ?? 'health',
    });
  // A selected draft whose file does not load: it can still be deleted.
  const brokenDraft =
    selected?.location === 'drafts' && entry.errorMessage
      ? entries.entries.find(
          (item) =>
            item.location === 'drafts' &&
            item.trait_id === selected.traitId &&
            item.method === selected.method,
        )
      : undefined;
  // The Evidence tab lists what is written: a half-written source shows with
  // a placeholder name (and, without a link, as plain text).
  const evidence: ShownEvidence | undefined = entry.manual
    ? {
        sources: entry.manual.evidence.sources.map((source) => ({
          ...source,
          name: source.name || `${source.id} (no name yet)`,
        })),
        findings: entry.manual.evidence.findings,
      }
    : entry.draft?.evidence;
  // "Draft from the run of Nov 19, 2026, 03:12 PM · Qwen 2.5 7B": the start
  // and the model the Runs tab shows for that run, leaving out what is not
  // known.
  const run = draftRun?.run_id === detail?.summary.run_id ? draftRun : null;
  const runDate = run
    ? plainDate(run.started_at)
    : detail?.summary.drafted_at
      ? plainDate(detail.summary.drafted_at)
      : '';
  const runWriter = run
    ? (modelLabel(models.models, run.model) ??
      (run.drafter === 'template' ? 'template text' : ''))
    : '';
  // The Seed tab: the seed the next run starts from (each run's own seed
  // shows on its card in the Runs tab).
  const seedOfTrait = savedSeed ?? null;
  // The run that drafted the approved pipeline entry of the trait.
  const approvedRunId =
    entries.entries.find(
      (item) =>
        item.location === 'pipeline' &&
        item.trait_id === detail?.summary.trait_id,
    )?.run_id ?? null;
  const hasDraftFile = entries.entries.some(
    (item) =>
      item.location === 'drafts' &&
      item.trait_id === detail?.summary.trait_id &&
      item.method === 'pipeline',
  );
  // The run whose draft is the trait's draft file, also when the open entry
  // is the catalog's copy.
  const draftRunId =
    detail?.summary.location === 'drafts'
      ? detail.summary.run_id
      : entries.entries.find(
          (item) =>
            item.location === 'drafts' &&
            item.method === 'pipeline' &&
            item.trait_id === detail?.summary.trait_id,
        )?.run_id;
  const stillMissing =
    missing.length > 0
      ? `${countOf(missing.length, 'thing')} still missing`
      : '';
  const firstPassBlocked = entry.isDirty
    ? 'save the edits first'
    : stillMissing;
  // An approved file is served as it is: approving it again changes nothing.
  const isApproved =
    detail?.summary.location !== 'drafts' &&
    detail?.summary.state === 'approved';
  const tabItems = tabs.map((value) => ({
    value,
    label:
      tabLabels[value] +
      ((value === 'edit' && entry.isDirty) || (value === 'seed' && seedDirty)
        ? ' •'
        : ''),
  }));
  // Manual entries can have a pipeline counterpart with the same trait id.
  const entryIds = entries.entries
    .filter((item) => catalogOf(item) === 'pipeline')
    .map((item) => item.trait_id);

  // Keyed by the load, not the hash: a save keeps the editor (its folds, the
  // focus); a reload from disk starts it afresh.
  const editorKey = detail
    ? `${detail.summary.location}/${detail.summary.method}/${detail.summary.trait_id}/${entry.version}`
    : '';
  const editorBody =
    entry.manual && detail ? (
      <ManualEditor
        key={editorKey}
        draft={entry.manual}
        onChange={entry.updateManual}
        missing={missing}
        firstPass={
          detail.summary.location === 'drafts'
            ? {
                blocked: firstPassBlocked,
                taken: firstPass.taken || detail.first_pass_taken,
                isTaking: firstPass.isTaking,
                message: firstPass.message,
                onTake: () => void handleFirstPass(),
              }
            : null
        }
      />
    ) : entry.draft && detail ? (
      <EntryEditor
        key={editorKey}
        entry={entry.draft}
        onChange={entry.updateDraft}
      />
    ) : null;
  // Each field offers to put back its saved value; a save sets a new one.
  const editor = (
    <SavedVersionContext.Provider value={detail?.content_sha256 ?? ''}>
      {editorBody}
    </SavedVersionContext.Provider>
  );

  return (
    <div className="ui-page-stack gap-md py-md">
      <section className="ui-panel-gradient p-lg" data-tooltip-boundary>
        <div className="flex flex-wrap items-start justify-between gap-md">
          <div>
            <p className="ui-eyebrow">curator</p>
            <h1 className="ui-detail-title">Curate trait entries.</h1>
          </div>
          <div className="flex flex-wrap gap-sm">
            <Button onClick={() => void startNew('new-pipeline')}>
              New pipeline trait
            </Button>
            <Button
              variant="secondary"
              onClick={() => void startNew('new-manual')}
            >
              New manual draft
            </Button>
          </div>
        </div>
        <div className="mt-md flex flex-wrap gap-2xs">
          <StatPill
            label="Drafts"
            value={String(status.drafts)}
            tooltip="Draft files waiting for review, of either method."
          />
          {status.catalogs.map((catalog) => (
            <StatPill
              key={catalog.name}
              label={formatCatalogLabel(catalog.name)}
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
          <ul className="mt-sm grid gap-4xs">
            {skippedFiles.map((line) => (
              <li
                key={line}
                className="text-xs leading-regular text-warning-content wrap-anywhere"
              >
                Skipped by the catalog loader: {line}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <div className="grid grid-cols-1 items-start gap-md lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        <EntryList
          entries={entries.entries}
          selected={mode === 'entry' ? selected : null}
          isLoading={entries.isLoading}
          errorMessage={entries.errorMessage}
          onSelect={selectEntry}
          onReload={() => void entries.reload()}
        />

        <div
          ref={workspaceRef}
          className="grid min-w-0 scroll-mt-md grid-cols-1 gap-md"
        >
          {notice ? (
            <p className="ui-panel-accent text-sm" role="status">
              {notice}
            </p>
          ) : null}

          {mode === 'new-pipeline' ? (
            <>
              <SeedForm
                key={formId}
                mode="new"
                seeds={seed.seeds}
                takenIds={entryIds}
                models={models.models}
                discovery={seed.discovery}
                isBusy={seed.isBusy}
                isDrafting={firstRun.formId === formId && firstRun.isBusy}
                errorMessage={seed.errorMessage}
                onDiscover={seed.discover}
                onSave={seed.save}
                onDraft={(id, modelId) => void handleFirstRun(id, modelId)}
                onDirtyChange={setSeedDirty}
              />
              {firstRun.formId === formId && firstRun.error ? (
                <p className="ui-panel-error" role="alert">
                  {firstRun.error}
                </p>
              ) : null}
            </>
          ) : mode === 'new-manual' ? (
            <NewManualDraft
              key={formId}
              takenIds={entries.entries
                .filter(
                  (item) =>
                    item.location === 'drafts' && item.method === 'manual',
                )
                .map((item) => item.trait_id)}
              isCreating={creating.formId === formId && creating.isBusy}
              errorMessage={creating.formId === formId ? creating.error : ''}
              onCreate={(id, name, category) =>
                void handleCreateManual(id, name, category)
              }
            />
          ) : !selected ? (
            <div className="ui-empty-state">
              Pick an entry from the list to preview, edit and approve it, or
              start a new pipeline trait or manual draft.
            </div>
          ) : entry.errorMessage ? (
            <div className="ui-panel-error flex flex-wrap items-center justify-between gap-sm">
              <p className="min-w-0 wrap-anywhere">{entry.errorMessage}</p>
              <div className="flex flex-wrap gap-sm">
                <Button onClick={() => void entry.reload()}>Retry</Button>
                {brokenDraft?.content_sha256 ? (
                  <Button
                    variant="danger"
                    onClick={() =>
                      void handleDelete(
                        brokenDraft,
                        brokenDraft.content_sha256 ?? '',
                      )
                    }
                  >
                    Delete draft
                  </Button>
                ) : null}
              </div>
            </div>
          ) : !detail ? (
            <div className="ui-empty-state" role="status">
              Loading entry…
            </div>
          ) : (
            <>
              <section className="ui-panel p-md sm:p-lg">
                <div className="sm:flex sm:items-start sm:justify-between sm:gap-md">
                  <div className="min-w-0">
                    <p className="ui-eyebrow wrap-anywhere">
                      {detail.summary.location} / {detail.summary.trait_id}
                    </p>
                    <h2 className="ui-section-title wrap-anywhere">
                      {detail.summary.name}
                    </h2>
                  </div>
                  <div className="min-w-0 sm:mt-2xs sm:max-w-[50%] sm:text-right">
                    <div className="mt-2xs flex flex-wrap items-center gap-2xs sm:mt-0 sm:justify-end">
                      <span className="ui-badge">
                        {formatCatalogLabel(catalogOf(detail.summary))}
                      </span>
                      <EntryStateBadge state={detail.summary.state} />
                      {detail.summary.same_as_approved ? (
                        <span
                          className="ui-result-badge ui-badge-success"
                          title="This draft is the approved entry, unchanged: edit it to start a new version."
                        >
                          = approved
                        </span>
                      ) : null}
                      {missing.length > 0 ? (
                        <span className="ui-result-badge ui-badge-warning">
                          {countOf(missing.length, 'thing')} missing
                        </span>
                      ) : null}
                    </div>
                    {detail.summary.run_id ? (
                      <p
                        className="ui-detail-note mt-2xs wrap-anywhere"
                        title={`run ${detail.summary.run_id}`}
                      >
                        {runDate
                          ? `Draft from the run of ${runDate}`
                          : `Draft from run ${detail.summary.run_id}`}
                        {runWriter ? ` · ${runWriter}` : ''}
                      </p>
                    ) : null}
                    {detail.summary.reviewer ? (
                      <p className="ui-detail-note">
                        Reviewed by {detail.summary.reviewer}
                      </p>
                    ) : null}
                  </div>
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
                <ActionBar
                  key={`${detail.summary.location}/${detail.summary.trait_id}`}
                  catalog={catalogOf(detail.summary)}
                  isDirty={entry.isDirty}
                  approved={isApproved}
                  errorCount={errorCount}
                  onShowChecks={() => changeTab('evidence')}
                  approveBlocked={stillMissing}
                  isApproving={approval.isApproving}
                  result={approval.result}
                  errorMessage={approval.errorMessage}
                  onApprove={(reviewer, force) =>
                    void handleApprove(reviewer, force)
                  }
                  onDelete={
                    detail.summary.location === 'drafts'
                      ? () =>
                          void handleDelete(
                            detail.summary,
                            detail.content_sha256,
                          )
                      : undefined
                  }
                />
              </section>

              {entry.isStale || approval.isStale ? (
                <div
                  className="ui-panel-error flex flex-wrap items-center justify-between gap-sm"
                  role="alert"
                >
                  <p>
                    The file changed on disk since you opened it, so it was not{' '}
                    {entry.isStale ? 'saved' : 'changed'}. Reload it to review
                    the version on disk
                    {entry.isDirty ? '; your unsaved edits will be lost' : ''}.
                  </p>
                  <Button onClick={reloadEntry}>Reload entry</Button>
                </div>
              ) : null}

              <WorkBar
                isDirty={entry.isDirty}
                showSave={shownTab === 'edit'}
                isSaving={entry.isSaving}
                onSave={() => void handleSave()}
                onDiscard={discardEdits}
                saveErrors={entry.saveErrors}
                tabs={tabItems}
                tab={shownTab}
                onTab={changeTab}
                idPrefix={tabIdPrefix}
              >
                {shownTab === 'preview' ? (
                  <>
                    <PreviewSwitch view={previewView} onView={setPreviewView} />
                  </>
                ) : null}
                {shownTab === 'edit' ? (
                  // Two columns need a wide screen.
                  <span className="hidden xl:inline-flex">
                    <Checkbox
                      checked={sideBySide}
                      onChange={setSideBySide}
                      label="Preview beside"
                      tooltip="Show the preview next to the editor."
                    />
                  </span>
                ) : null}
              </WorkBar>

              <EvidenceJumpContext.Provider value={showEvidence}>
                <div
                  id={`${tabIdPrefix}-panel`}
                  role="tabpanel"
                  aria-labelledby={`${tabIdPrefix}-tab-${shownTab}`}
                  className="grid min-w-0 grid-cols-1 gap-md"
                >
                  {shownTab === 'preview' ? (
                    <PreviewPanel
                      live={live}
                      hasEntry={previewRequest !== null}
                      note="The public pages as they will look once approved; they follow your unsaved edits."
                      view={previewView}
                      onView={setPreviewView}
                      showSwitch={false}
                    />
                  ) : null}

                  {shownTab === 'edit' ? (
                    besides ? (
                      <div className="grid min-w-0 gap-md xl:grid-cols-2">
                        <div className="min-w-0">{editor}</div>
                        <div className="curator-preview-column min-w-0 xl:sticky xl:top-24 xl:max-h-[calc(100vh-7rem)] xl:overflow-y-auto">
                          <PreviewPanel
                            live={live}
                            hasEntry={previewRequest !== null}
                            view={previewView}
                            onView={setPreviewView}
                          />
                        </div>
                      </div>
                    ) : (
                      editor
                    )
                  ) : null}

                  {shownTab === 'seed' && seedOfTrait ? (
                    <SeedForm
                      key={`${seedOfTrait.trait_id}-${JSON.stringify(seedOfTrait).length}-${seed.seeds.length}`}
                      mode="trait"
                      initial={seedOfTrait}
                      seeds={seed.seeds}
                      models={models.models}
                      discovery={seed.discovery}
                      isBusy={seed.isBusy}
                      isDrafting={seedRun}
                      errorMessage={seed.errorMessage}
                      onDiscover={seed.discover}
                      onSave={seed.save}
                      onDraft={(id, modelId) => void handleSeedRun(id, modelId)}
                      onDirtyChange={setSeedDirty}
                    />
                  ) : null}

                  {shownTab === 'evidence' && evidence ? (
                    <EntryEvidencePanel
                      checks={detail.checks}
                      evidence={evidence}
                      sourcesNote={
                        isManual
                          ? undefined
                          : 'Single papers, studies and marker records the pipeline found in the GWAS Catalog, Europe PMC and dbSNP.'
                      }
                      onEditPlace={(id, place) =>
                        entry.manual
                          ? entry.updateManual((current) =>
                              withPlace(current, id, place),
                            )
                          : entry.updateDraft((current) =>
                              withPlace(current, id, place),
                            )
                      }
                      onDeletePlace={(id) =>
                        entry.manual
                          ? entry.updateManual((current) =>
                              withoutFinding(current, id),
                            )
                          : entry.updateDraft((current) =>
                              withoutFinding(current, id),
                            )
                      }
                    />
                  ) : null}

                  {shownTab === 'runs' ? (
                    <RunsPanel
                      key={detail.summary.trait_id}
                      traitId={detail.summary.trait_id}
                      inUseRunId={draftRunId ?? null}
                      approvedRunId={approvedRunId}
                      hasDraftFile={hasDraftFile}
                      currentSeed={
                        seed.seeds.find(
                          (item) => item.trait_id === detail.summary.trait_id,
                        ) ?? null
                      }
                      onUseSeed={(runSeed) => seed.save(runSeed, [])}
                      models={models.models}
                      onChanged={() => {
                        refreshLists();
                        models.reload(); // its drafting time changed
                      }}
                      onAdopted={() => {
                        // The open file is the trait's draft only in drafts/;
                        // reloadEntry asks before it drops unsaved edits.
                        if (
                          detail.summary.location === 'drafts' &&
                          detail.summary.method === 'pipeline'
                        ) {
                          reloadEntry();
                        } else {
                          refreshLists();
                        }
                      }}
                    />
                  ) : null}
                </div>
                {evidenceShown && evidence ? (
                  <EvidenceModal
                    evidence={evidence}
                    id={evidenceShown}
                    onClose={() => setEvidenceShown(null)}
                    onOpenTab={() => openEvidenceTab(evidenceShown)}
                  />
                ) : null}
              </EvidenceJumpContext.Provider>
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
      <div className="ui-empty-state">Checking whether the curator is on…</div>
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
