/**
 * A toast (F112) and the place they stand in, on Radix's toast: an icon for its type, its words, the action
 * it may have, and a cross. Where it may show an error's detail, which it is told, one that has any has a copy
 * button in the icon's place. Which toasts there are, and when each goes, is the page's.
 */

import { forwardRef, type ComponentPropsWithoutRef, type ComponentRef, type ReactNode } from 'react';
import * as ToastPrimitive from '@radix-ui/react-toast';
import { Check, Copy } from 'lucide-react';
import { ClearButtonIcon } from './clear-button-icon';
import { cn } from './cn';
import { toastIconMap, toastToneStyles } from './toast-look';
import { useCopyToClipboard } from './use-copy-to-clipboard';

export type ToastType = 'success' | 'error' | 'warning' | 'info';

interface ToastAction {
  id: string;
  label: string;
  onClick?: () => void;
  testId?: string;
}

export interface ToastOptions {
  duration?: number;
  action?: ToastAction;
  /** Error detail the copy button puts on the clipboard. */
  diagnostics?: string;
}

export interface Toast extends ToastOptions {
  id: string;
  type: ToastType;
  message: string;
}

interface ToastProps extends Omit<ComponentPropsWithoutRef<typeof ToastPrimitive.Root>, 'duration' | 'onOpenChange'> {
  toast: Toast;
  onRemove: (id: string) => void;
  /** Whether it may show an error's detail, the toast's diagnostics. */
  exposeInternals: boolean;
}

const DEFAULT_TOAST_DURATION_MS = 15000;

export const ToastComponent = forwardRef<ComponentRef<typeof ToastPrimitive.Root>, ToastProps>(({ toast, onRemove, exposeInternals, className, ...props }, ref) => {
  const tone = toastToneStyles[toast.type];
  const { copyState, copy } = useCopyToClipboard();
  const showCopyButton = exposeInternals && !!toast.diagnostics;

  return (
    <ToastPrimitive.Root
      ref={ref}
      // A press on it is not outside what stands open under it (pop-sheet.tsx).
      data-toast-id={toast.id}
      data-toast-level={toast.type}
      data-testid="app-shell.toast.item"
      {...props}
      duration={toast.duration ?? DEFAULT_TOAST_DURATION_MS}
      role="status"
      aria-live="polite"
      data-toast-type={toast.type}
      onOpenChange={(open) => {
        if (!open) onRemove(toast.id);
      }}
      className={cn(
        'group pointer-events-auto relative w-full max-w-sm overflow-hidden rounded-lg border shadow-lg transition-all',
        'data-[state=open]:animate-in data-[state=closed]:animate-out data-[swipe=end]:animate-out',
        'data-[state=closed]:fade-out-80 data-[state=closed]:slide-out-to-right-full',
        'data-[state=open]:slide-in-from-top-full data-[state=open]:sm:slide-in-from-bottom-full',
        tone.container,
        className,
      )}
    >
      <div className="p-4">
        <div className="flex items-center gap-3">
          <div className="flex-shrink-0 leading-none">
            {showCopyButton ? (
              <button
                type="button"
                onClick={() => {
                  copy(`[${toast.type.toUpperCase()}] ${toast.message}\n\n--- Diagnostics ---\n${toast.diagnostics}`);
                }}
                className="inline-flex items-center justify-center rounded-md focus:outline-hidden focus:ring-2 focus:ring-offset-2 cursor-pointer"
                aria-label="Copy toast details"
                data-testid="app-shell.toast.copy-button"
                data-copy-state={copyState}
              >
                {copyState === 'success' ? (
                  <Check className="w-4 h-4" />
                ) : (
                  <>
                    <span className="text-lg group-hover:hidden group-focus-within:hidden">{toastIconMap[toast.type]}</span>
                    <Copy className="hidden w-4 h-4 group-hover:block group-focus-within:block" />
                  </>
                )}
              </button>
            ) : (
              <span className="text-lg">{toastIconMap[toast.type]}</span>
            )}
          </div>
          <div className="flex flex-1 flex-col gap-2 overflow-hidden">
            <ToastPrimitive.Title className="text-base font-medium overflow-hidden line-clamp-3">{toast.message}</ToastPrimitive.Title>
            {toast.action && (
              <button
                type="button"
                onClick={toast.action.onClick}
                className={cn(
                  'inline-flex w-max items-center justify-center rounded-md px-3 py-1 text-xs font-semibold transition focus:outline-hidden focus:ring-2 focus:ring-offset-2 cursor-pointer',
                  tone.action,
                )}
                data-testid={toast.action.testId ?? `app-shell.toast.action.${toast.action.id}`}
              >
                {toast.action.label}
              </button>
            )}
          </div>
          <ToastPrimitive.Close className="inline-flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-md focus:outline-hidden focus:ring-2 focus:ring-offset-2 hover:opacity-75 cursor-pointer">
            <span className="sr-only">Close</span>
            <ClearButtonIcon className="w-4 h-4" />
          </ToastPrimitive.Close>
        </div>
      </div>
    </ToastPrimitive.Root>
  );
});
ToastComponent.displayName = 'ToastComponent';

/** Where the toasts stand, each its child. */
export function ToastStack({ children }: { children: ReactNode }) {
  return (
    <ToastPrimitive.Provider swipeDirection="right">
      {children}
      <ToastPrimitive.Viewport
        data-testid="app-shell.toast.viewport"
        className="fixed bottom-0 right-0 z-[100] flex max-h-[calc(100vh/var(--zoom))] w-full flex-col-reverse gap-3 p-4 sm:bottom-0 sm:right-0 sm:top-auto sm:flex-col md:max-w-[420px]"
      />
    </ToastPrimitive.Provider>
  );
}
