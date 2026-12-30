/**
 * The toast's look by its type, the mockup's (PilotAppSpecs design/mockup/style.css, "Toasts"): a card on
 * the page's background, sliding in from above, its action a small button's size. At 380px at most it
 * stands 24px from the right edge of its place, 420px wide; off a phone it is lifted to 24px from the bottom
 * too. An error or a warning is told apart by its border.
 */

const look = [
  'max-w-[380px] rounded-[var(--radius)] border-border bg-background text-foreground shadow-[var(--shadow-lg)]',
  'animate-toast-in off-phone:bottom-2',
  '[&>div]:px-3.5 [&>div]:py-2.5',
].join(' ');

const action = 'border border-primary-edge bg-primary-strong text-sm text-primary-foreground hover:bg-primary-edge focus:ring-ring';

export const toastToneStyles = {
  success: { container: look, action },
  error: { container: `${look} border-destructive/60`, action },
  warning: { container: `${look} border-warning/60`, action },
  info: { container: look, action },
} as const;

export const toastIconMap = {
  success: '✓',
  error: '✕',
  warning: '⚠',
  info: 'ℹ',
} as const;
