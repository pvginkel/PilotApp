/**
 * A copy button, every copy in the app's one (F187.4): a press puts what it copies on the clipboard,
 * its icon then the check in the success green for 1.5 s and a toast saying so, or, where the
 * browser refuses the copy, an error toast and no check (use-copy.ts). In a menu it is a row, its
 * icon and its words. The link icon is one (link-button.tsx).
 */

import { Check, Copy, type LucideIcon } from 'lucide-react';
import { useCopy, type Copied } from '@/hooks/use-copy';
import { cn } from '@/lib/utils';

interface CopyButtonProps {
  /** What it puts on the clipboard: text, or a thing's link and its name. */
  content: Copied;
  /** What it copies, its tooltip and its name: "Copy the document’s text". */
  title: string;
  /** What it copies in its toasts: "document’s text". */
  noun: string;
  icon?: LucideIcon;
  /** Its words beside its icon, a menu's row. */
  label?: string;
  role?: 'menuitem';
  className?: string;
  testId: string;
}

export function CopyButton({ content, title, noun, icon: Icon = Copy, label, role, className, testId }: CopyButtonProps) {
  const { copied, copy } = useCopy(noun);
  const Shown = copied ? Check : Icon;
  return (
    <button
      type="button"
      role={role}
      className={cn('btn btn-ghost btn-sm', label === undefined && 'btn-icon', copied && 'copied', className)}
      onClick={() => copy(content)}
      title={title}
      aria-label={label === undefined ? title : undefined}
      data-testid={testId}
      data-copy-state={copied ? 'success' : 'idle'}
      data-link={typeof content === 'string' ? undefined : content.link}
    >
      <Shown className="icon" aria-hidden="true" />
      {label}
    </button>
  );
}
