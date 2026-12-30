/**
 * A conversation's transcript off a phone (F150.24): it opens in the session log's popover, in its
 * place and of its size. Its head is "Conversation" under its icon, the conversation's id its tooltip,
 * over the caller's environment in a work item's env chip, going nowhere though environments link, the
 * session and "Open", with no Discuss. One that did not load says so in its body's place. The same on
 * a phone is conversation-overlay.touch.test.tsx's; that its address opens it and its cross closes it,
 * what streams into it and that its Stop is taken are tests/chat/conversation-transcript.spec.ts's.
 */

import { useRef, type ComponentProps, type ReactNode } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { ConversationSheet } from '@/components/overlay/conversation-overlay';
import { linker } from '@/lib/links';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { SessionLog } from '@/testing/session-log';
import { conversation, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const NAME = 'RecipeBox-2';
const FIX = conversation({ title: 'How is the fix going?', environment: { id: 'env-2', name: NAME }, session: 'ui-sweep-triage' });

/** The transcript's overlay, its transcript the words of its first message. */
function Sheet(over: Partial<Pick<ComponentProps<typeof ConversationSheet>, 'conversation' | 'failed'>>) {
  const body = useRef<HTMLDivElement>(null);
  return (
    <ConversationSheet conversationId={FIX.id} conversation={FIX} failed={false} onStop={() => writes().stopConversation(FIX.id)} body={body} {...over}>
      How is the fix going?
    </ConversationSheet>
  );
}

/** What opens over the timeline of the project's screen, in the stage it fills. */
const staged = (overlay: ReactNode) => (
  <InProject>
    <div className="flex h-window flex-col">
      <div className="stage">{overlay}</div>
    </div>
  </InProject>
);

test('opens in the session log’s popover, in its place and of its size', async () => {
  // Tall enough that the popover stands at its full height.
  await page.viewport(1280, 1200);
  const screen = await mount(staged(<SessionLog work={work()} />));
  const [overlay, title] = [screen.getByTestId('overlay'), screen.getByTestId('overlay.title')];
  await expect.element(title).toHaveTextContent('Session log');
  const frame = boxOf(overlay);

  await screen.rerender(staged(<Sheet />));
  await expect.element(title).toHaveTextContent('Conversation');
  await expect.element(overlay).toHaveClass('pop');
  expect(boxOf(overlay)).toEqual(frame);
});

test('its head is Conversation, its id its tooltip, over the environment’s chip, which goes nowhere, the session and Open, with no Discuss', async () => {
  const link = linker({
    ticket_id_pattern: '[A-Z]+-\\d+',
    ticket_url_template: null,
    environment_link_base_url: 'https://kubecoder.example',
    environments: [{ id: 'env-2', name: NAME }],
  });
  const screen = await mount(staged(<Sheet />), { link });
  const [head, title, sub] = ['head', 'title', 'sub'].map((part) => screen.getByTestId(`overlay.${part}`));
  const [environment, icon, session, state] = ['environment', 'environment.icon', 'session', 'state'].map((part) => screen.getByTestId(`conversation.${part}`));

  await expect.element(title).toHaveTextContent('Conversation');
  await expect.element(title).toHaveAttribute('title', `Conversation ${FIX.id}`);
  await expect.element(title.css('svg.lucide-phone-incoming')).toBeVisible();
  // A work item's env chip, its name and its tooltip, going nowhere though environments link (F93).
  await expect.element(environment).toHaveTextContent(NAME);
  await expect.element(environment).toHaveAttribute('title', NAME);
  await expect.element(environment).toHaveClass('chip', 'env');
  expect(sub.css('a, [role="link"]').query()).toBeNull();
  await expect.element(icon).not.toBeVisible();
  await expect.element(session).toHaveTextContent('· ui-sweep-triage');
  await expect.element(state).toHaveTextContent('· Open');
  expect(sub.element().textContent).toBe('RecipeBox-2· ui-sweep-triage· Open');
  expect(head.getByRole('button', { name: 'Discuss' }).query()).toBeNull();
});

test('one whose read failed, or whose address names no conversation of the project, reads “The conversation did not load.”, with no transcript', async () => {
  const screen = await mount(staged(<Sheet conversation={undefined} failed />));
  await expect.element(screen.getByTestId('overlay.failed')).toHaveTextContent('The conversation did not load.');
  expect(screen.getByTestId('overlay').element().textContent).not.toContain('How is the fix going?');
});
