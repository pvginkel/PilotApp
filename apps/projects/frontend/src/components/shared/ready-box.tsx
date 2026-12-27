/**
 * The box of a project that is ready for its next step (F48.1, D119; F48.3): a border, as wide as
 * what it holds and centred, around one small primary button and a muted line; off a phone the
 * button left of the line, on one above it (the mockup's `.create-ready`). Stuck, it stands at the
 * foot of what scrolls it, 12px up, lifted by a shadow over what scrolls under it, and at that
 * content's end once scrolled there (`.create-ready.stuck`). Its place beyond those is its user's.
 */

import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

interface ReadyBoxProps {
  stuck?: boolean;
  /** Its user's classes, for its place. */
  className?: string;
  testId: string;
  children: ReactNode;
}

export function ReadyBox({ stuck = false, className, testId, children }: ReadyBoxProps) {
  return (
    <div
      className={cn(
        'flex max-w-full items-center gap-3.5 self-center rounded-lg border py-2.5 pr-[18px] pl-2.5 text-center text-sm/[1.6] text-muted-foreground phone:flex-col phone:gap-2 phone:px-[18px] phone:pt-3.5 phone:pb-3',
        stuck && 'sticky bottom-3 z-[2] mt-3 bg-background shadow-[var(--shadow-md)]',
        className,
      )}
      data-testid={testId}
    >
      {children}
    </div>
  );
}
