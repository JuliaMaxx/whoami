import type { EndedRun } from '../context/ActiveRunsContext';
import type { ActiveRunInfo, ModelInfo } from '../types/api';

// "3:12" since the run started.
export function elapsed(startedAt: string, now: number) {
  const seconds = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`;
}

// "Caffeine draft ready: 0 errors, 3 warnings", or why there is none.
export function endedMessage({ info, record }: EndedRun) {
  const name = info.trait_name;
  if (record?.cancelled || (!record && info.cancelling)) {
    return `${name}: run cancelled, no draft written`;
  }
  if (!record) {
    return `${name}: the run ended`;
  }
  if (record.error) {
    return `${name}: the run failed (${record.error})`;
  }
  if (info.kind === 'discover') {
    return `${name}: ${record.suggestions?.length ?? 0} suggestions ready`;
  }
  const checks = record.checks ?? [];
  const errors = checks.filter((check) => check.level === 'error').length;
  const warnings = checks.length - errors;
  return `${name} draft ready: ${errors} error${errors === 1 ? '' : 's'}, ${warnings} warning${warnings === 1 ? '' : 's'}`;
}

// Only finished, retained runs have something to open.
export function endedWithSavedRun({ info, record }: EndedRun) {
  return Boolean(
    info.kind !== 'discover' &&
    record?.completed_at &&
    !record.cancelled &&
    !record.error &&
    (record.drafter || record.draft_path),
  );
}

// A successful research run opens the draft; a redraft opens the Runs tab.
export function endedWithDraft({ info, record }: EndedRun) {
  return (
    info.kind === 'research' &&
    endedWithSavedRun({ info, record }) &&
    Boolean(record?.draft_path)
  );
}

// "11 min 15 s" (or "45 s") instead of a bare count of seconds.
export function duration(seconds: number) {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  return minutes > 0 ? `${minutes} min ${whole % 60} s` : `${whole} s`;
}

// The pipeline's step names in plain words. A step about one marker carries
// its rsID after the name ("resolve rs762551").
const STEP_LABELS: Record<string, string> = {
  acquire: 'Search the sources',
  resolve: 'Look up the marker in dbSNP',
  findings: 'Collect the findings',
  sentence_findings: 'Read the sentences of the papers',
  studied_alleles: 'Check the alleles the studies used',
  background: 'Background reading',
  suggestions: 'Build the suggestions',
  checks: 'Run the checks',
  draft_llm: 'Write the draft (model)',
  draft_template: 'Write the draft (template)',
};

export function stepLabel(name: string) {
  const [step, ...rest] = name.split(' ');
  const label = STEP_LABELS[step];
  if (!label) {
    return name;
  }
  return rest.length > 0 ? `${label}: ${rest.join(' ')}` : label;
}

// A local model drafts one at a time (the API answers 409 otherwise), so
// buttons that would start one are disabled while one runs. Returns why, or ''.
export function localModelBusy(
  runs: ActiveRunInfo[],
  models: ModelInfo[],
): string {
  const local = new Set(models.map((model) => model.model));
  const busy = runs.find(
    (run) => run.kind !== 'discover' && run.model && local.has(run.model),
  );
  return busy
    ? `a local model is drafting ${busy.trait_name}; one local draft at a time`
    : '';
}

// "19 Nov 2026, 10:44" in the browser's time zone.
export function plainDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// A run's warnings in three groups: failed requests (with their URLs, which
// can be long), notes about the evidence and notes about the drafting.
export type WarningGroups = {
  network: string[];
  urls: string[];
  evidence: string[];
  drafting: string[];
};

const URL_PATTERN = /https?:\/\/[^\s'",)]+/g;
const NETWORK =
  /https?:\/\/|HTTP [45]\d\d|URLError|timed out|timeout|\b503\b|connection (?:refused|reset)/i;
const DRAFTING =
  /\bmodel\b|template|slot|prompt|context|tokens?\b|dropped|metrics|\bdraft|ollama|num_ctx/i;

export function groupWarnings(warnings: string[]): WarningGroups {
  const groups: WarningGroups = {
    network: [],
    urls: [],
    evidence: [],
    drafting: [],
  };
  for (const warning of warnings) {
    if (NETWORK.test(warning)) {
      groups.network.push(warning);
      for (const url of warning.match(URL_PATTERN) ?? []) {
        if (!groups.urls.includes(url)) {
          groups.urls.push(url);
        }
      }
    } else if (DRAFTING.test(warning)) {
      groups.drafting.push(warning);
    } else {
      groups.evidence.push(warning);
    }
  }
  return groups;
}

// "1 thing", "3 things".
export function countOf(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}

// A file path as the project names it: "thesis/first-pass/manual/x.json"
// instead of the whole path on the server's disk.
export function projectPath(path: string) {
  const parts = path.split(/[\\/]/);
  const start = Math.max(
    parts.lastIndexOf('curation'),
    parts.lastIndexOf('thesis'),
    parts.lastIndexOf('data'),
  );
  return start >= 0 ? parts.slice(start).join('/') : path;
}
