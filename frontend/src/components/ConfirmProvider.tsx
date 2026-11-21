import {
  type ReactNode,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from 'react';

import {
  type ConfirmOptions,
  ConfirmContext,
} from '../context/ConfirmContext';
import Button from './Button';

type Pending = ConfirmOptions & { resolve: (answer: boolean) => void };

// The dialog behind useConfirm(): one question at a time, Escape or a tap
// outside answers "no", focus starts on the safe button.
function ConfirmDialog({
  pending,
  onAnswer,
}: {
  pending: Pending;
  onAnswer: (answer: boolean) => void;
}) {
  const ids = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);
  const answerRef = useRef(onAnswer);
  useEffect(() => {
    answerRef.current = onAnswer;
  });

  useEffect(() => {
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    cancelRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopImmediatePropagation();
        answerRef.current(false);
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      opener?.focus({ preventScroll: true });
    };
  }, []);

  return (
    <div
      className="ui-modal-backdrop"
      // Above any other dialog (a link popup asks before deleting a place).
      style={{ zIndex: 60 }}
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) {
          onAnswer(false);
        }
      }}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        aria-describedby={pending.message ? `${ids}-text` : undefined}
        className="ui-search-modal mt-0 max-w-[32rem]"
      >
        <h2 id={`${ids}-title`} className="text-lg font-semibold text-content">
          {pending.title}
        </h2>
        {pending.message ? (
          <div
            id={`${ids}-text`}
            className="ui-item-body mt-xs wrap-anywhere"
          >
            {pending.message}
          </div>
        ) : null}
        <div className="mt-lg flex flex-wrap justify-end gap-sm">
          <Button
            ref={cancelRef}
            variant="secondary"
            onClick={() => onAnswer(false)}
          >
            {pending.cancelLabel ?? 'Cancel'}
          </Button>
          <Button
            variant={pending.danger ? 'danger' : 'primary'}
            onClick={() => onAnswer(true)}
          >
            {pending.confirmLabel ?? 'OK'}
          </Button>
        </div>
      </div>
    </div>
  );
}

// Gives the app useConfirm(): a promise that settles when the curator picks.
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<Pending | null>(null);
  const pendingRef = useRef<Pending | null>(null);

  const confirm = useCallback(
    (options: ConfirmOptions) =>
      new Promise<boolean>((resolve) => {
        // A second question while one is open: the first counts as "no".
        pendingRef.current?.resolve(false);
        const next = { ...options, resolve };
        pendingRef.current = next;
        setPending(next);
      }),
    [],
  );

  function answer(value: boolean) {
    const current = pendingRef.current;
    pendingRef.current = null;
    setPending(null);
    current?.resolve(value);
  }

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {pending ? <ConfirmDialog pending={pending} onAnswer={answer} /> : null}
    </ConfirmContext.Provider>
  );
}
