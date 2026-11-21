// Brings one finding or source of the panel into view and marks it briefly.
export function scrollToEvidence(id: string) {
  const row = document.getElementById(`ev-${id}`);
  if (!row) {
    return;
  }
  row.scrollIntoView({ block: 'center', behavior: 'smooth' });
  row.classList.add('ring-2', 'ring-inset', 'ring-brand');
  window.setTimeout(() => row.classList.remove('ring-2', 'ring-inset', 'ring-brand'), 1800);
}
