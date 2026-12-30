/**
 * A conversation's transcript on a phone (F150.24), a view: the whole screen, an arrow back and no
 * cross, its head as off a phone but for the environment's chip, its icon alone, whose tap shows the
 * full name in a popover under it, on the screen; Stop taken at once, with no question first. That a
 * tap on the timeline opens it over the tabs and its arrow takes it off is
 * tests/timeline/conversations.spec.ts's, and its Stop reaching Pilot
 * tests/chat/conversation-transcript.spec.ts's.
 */

import { createRef } from 'react';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { ConversationSheet } from '@/components/overlay/conversation-overlay';
import { boxOf, FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { Opened } from '@/testing/sheet';
import { conversation } from '@/testing/timeline';
import { tapOn } from 'pilot-ui/testing/touch';

const FIX = conversation({ title: 'How is the fix going?', environment: { id: 'env-2', name: 'RecipeBox-2' }, session: 'ui-sweep-triage' });

/** The view on a phone, by its parts: `answering` while Pilot answers in it. */
async function viewed(answering: boolean) {
  await page.viewport(390, 844);
  const [onStop, onBack, body] = [vi.fn(() => Promise.resolve()), vi.fn(), createRef<HTMLDivElement>()];
  const view = (answers: boolean) => (
    <Opened view onClose={onBack}>
      <ConversationSheet conversationId={FIX.id} conversation={{ ...FIX, answering: answers }} failed={false} onStop={onStop} body={body}>
        How is the fix going?
      </ConversationSheet>
    </Opened>
  );
  const screen = await mount(view(answering));
  const overlay = (name: string) => screen.getByTestId(`overlay.${name}`);
  const part = (name: string) => screen.getByTestId(`conversation.${name}`);
  return {
    screen,
    redraw: (answers: boolean) => screen.rerender(view(answers)),
    onStop,
    onBack,
    root: screen.getByTestId('overlay'),
    head: overlay('head'),
    title: overlay('title'),
    sub: overlay('sub'),
    back: overlay('back'),
    close: overlay('close'),
    environment: part('environment'),
    icon: part('environment.icon'),
    popover: part('environment.popover'),
    state: part('state'),
    stop: part('stop'),
  };
}

test('is a view of the whole screen, its arrow back and no cross, its head as off a phone but for the environment’s chip, its icon alone whose tap shows the full name in a popover under it, on the screen', async () => {
  const at = await viewed(false);
  await expect.element(at.root).toHaveRole('dialog');
  expect(fromTheWindow(at.root)).toEqual(FILLED);
  await expect.element(at.title).toHaveTextContent('Conversation');
  expect(at.sub.element().textContent).toBe('RecipeBox-2· ui-sweep-triage· Open');
  expect(at.head.getByRole('button', { name: 'Discuss' }).query()).toBeNull();
  expect(at.close.query()).toBeNull();

  await expect.element(at.environment.css('.chip-label')).not.toBeVisible();
  await expect.element(at.icon).toHaveAccessibleName('RecipeBox-2');
  expect(at.popover.query()).toBeNull();
  await tapOn(at.icon);
  await expect.element(at.popover).toHaveTextContent('RecipeBox-2');
  const [under, pop] = [boxOf(at.icon), boxOf(at.popover)];
  expect(pop.top).toBeGreaterThan(under.bottom);
  expect(pop.left).toBeGreaterThanOrEqual(0);
  expect(pop.right).toBeLessThanOrEqual(390);
  await tapOn(at.icon);
  await expect.element(at.popover).not.toBeInTheDocument();

  await tapOn(at.back);
  expect(at.onBack).toHaveBeenCalledOnce();
});

test('its Stop is taken at a tap, with no question first, and is gone once Pilot no longer answers, the conversation open', async () => {
  const at = await viewed(true);
  await tapOn(at.stop);
  expect(at.onStop).toHaveBeenCalledOnce();
  expect(at.screen.getByRole('dialog', { name: 'Stop' }).query()).toBeNull();
  await at.redraw(false);
  await expect.element(at.stop).not.toBeInTheDocument();
  await expect.element(at.state).toHaveTextContent('· Open');
});
