import { createContext, useContext, type ReactNode } from 'react';

export type ConfirmOptions = {
  title: string;
  message?: ReactNode;
  // The button that goes ahead: "Delete", "Discard"... Default "OK".
  confirmLabel?: string;
  cancelLabel?: string;
  // A step that cannot be undone: the button shows in red.
  danger?: boolean;
};

export type Confirm = (options: ConfirmOptions) => Promise<boolean>;

// Asks before a step that loses work, in the app's own dialog. Without the
// provider (a test, a page outside it) it falls back to the browser's box.
export const ConfirmContext = createContext<Confirm>((options) =>
  Promise.resolve(window.confirm(options.title)),
);

export function useConfirm() {
  return useContext(ConfirmContext);
}
