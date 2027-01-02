import { createContext } from 'react';

/** What a part of the page says in a toast. */
export interface Toasts {
  /** With a `name` it takes the place of the page's last toast of that name. */
  showSuccess: (words: string, name?: string) => void;
  showError: (words: string, name?: string) => void;
  /** An error with its detail, which stands in the toast to copy where the stage lets a page show such. */
  showException: (words: string, error: unknown) => void;
}

export const ToastContext = createContext<Toasts | undefined>(undefined);
