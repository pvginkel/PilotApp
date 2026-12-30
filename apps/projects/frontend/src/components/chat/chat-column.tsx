import { useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react';
import { hasSize, ScrollBar, SizeObserver } from 'pilot-ui';
import { cn } from '@/lib/utils';
import type { ChatHome } from './chat-empty-state';

interface ChatColumnProps {
  /** Where it stands: in the side panel, or across a column of the timeline's width. */
  home: ChatHome;
  covered: boolean;
  /** The scrolling transcript's box, and the wrapper of what stands in it. */
  container?: RefObject<HTMLDivElement | null>;
  wrapper?: RefObject<HTMLDivElement | null>;
  /** The composer over the transcript's foot. */
  composer: ReactNode;
  /** What stands in the transcript. */
  children: ReactNode;
  testId: string;
}

/**
 * The chat where it stands: its transcript, scrolling, its composer over its foot, across it (mockup
 * M3): the project's chat (`project-chat.tsx`), a new project's (`new-project.tsx`) and a chat of
 * Chat's (`chat-conversation.tsx`). The transcript is padded by the composer's height,
 * `--composer-h`, which grows as the composer is typed in, and so is what a scroll into view keeps
 * clear of; its drawn bar runs down to the composer. In a page that is hidden the composer has no
 * height, and the padding stays as it was.
 */
export function ChatColumn({ home, covered, container, wrapper, composer, children, testId }: ChatColumnProps) {
  const column = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const scroller = container ?? body;
  const foot = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const composed = foot.current!;
    const fit = () => column.current!.style.setProperty('--composer-h', `${composed.offsetHeight}px`);
    if (hasSize(composed)) fit();
    const observer = new SizeObserver(fit);
    observer.observe(composed);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={column}
      className="project-chat relative flex min-h-0 flex-1 flex-col"
      inert={covered}
      data-testid={testId}
    >
      <div className="scroll-frame">
        {/* The browser's own scroll anchoring off: it would move the view a second time. */}
        <div
          ref={scroller}
          className="scroll-view relative overflow-y-auto [overflow-anchor:none] [scroll-padding-bottom:var(--composer-h,0px)]"
          data-testid="chat.body"
        >
          <div
            ref={wrapper}
            className={cn(
              'flex min-h-full flex-col gap-4',
              home === 'feed'
                ? 'mx-auto w-full max-w-(--column) px-6 pt-5 pb-[calc(20px_+_var(--composer-h,0px))] text-base/[1.6] [--person-width:75%] phone:px-3'
                : 'px-3.5 pt-2 pb-[calc(16px_+_var(--composer-h,0px))] text-base/[1.6]',
            )}
            data-testid="chat"
          >
            {children}
          </div>
        </div>
        <ScrollBar view={scroller} testId="chat.scrollbar" />
      </div>
      <div ref={foot} className="chat-foot">
        {composer}
      </div>
    </div>
  );
}
