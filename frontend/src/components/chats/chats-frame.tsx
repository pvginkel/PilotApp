/**
 * Chat's screen, its layout alone (chats.css; chat-screen.tsx): off a phone the list at the left,
 * its divider at its right edge, beside the conversation's column, New chat's picker over the
 * column; on one the list over the home's tab line, a page of the home, and over it, across the
 * screen, the view that shows, a chat's or a new chat's, or New chat's picker, the list out of
 * sight and inert under each, keeping its scroll. The Environments popup stands over the whole on
 * both. Out of sight the screen is inert, and what lies in it is out of view.
 */

import { useState, type ReactNode } from 'react';
import { ListDivider } from '@/components/shared/list-divider';
import { ScreenInView } from '@/hooks/use-screens';
import { cn } from '@/lib/utils';

interface ChatsFrameProps {
  phone: boolean;
  /** Chat is the screen that shows. */
  shown: boolean;
  /** On a phone a chat's view, or a new chat's, lies over the list. */
  over: boolean;
  /** On a phone the gone environment's picker's view lies over the chat's. */
  covered: boolean;
  list: ReactNode;
  /** The home's tab line, on a phone. */
  tabs: ReactNode;
  /** The conversation: its head and its column. */
  children: ReactNode;
  /** New chat's picker while it is open, else null. */
  picker: ReactNode;
  /** The Environments popup while it is open, else null. */
  popup: ReactNode;
}

export function ChatsFrame({ phone, shown, over, covered, list, tabs, children, picker, popup }: ChatsFrameProps) {
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  // Off a phone the column shows always.
  const viewing = !phone || over;
  // On a phone the list lies out of sight under every view.
  const under = phone && (over || picker !== null || popup !== null);
  return (
    <ScreenInView value={shown}>
      <section className={shown ? 'chats' : 'chats away'} inert={!shown} aria-label="Chat" data-testid="chats">
        <div ref={setColumns} className="cs">
          <div className={cn('cl-page', under && 'under')} inert={under}>
            {list}
            {phone ? tabs : <ListDivider columns={columns} testId="chats.list.divider" />}
          </div>
          {viewing && (
            <main className={cn('cv', covered && 'covered')} aria-label="The conversation" data-testid="chats.conversation">
              {children}
              {!phone && picker}
            </main>
          )}
        </div>
        {phone && picker}
        {popup}
      </section>
    </ScreenInView>
  );
}
