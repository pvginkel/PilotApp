/**
 * An archived project takes Bring back alone (D012): every close on its timeline stands disabled, a
 * decision's options, a question's field and Send, an action's paste-back and Done, a
 * confirmation's Yes and No, a notice's Read, a review's Reviewed, on its card and opened, and a
 * document's *Send answers*, until Bring back. That the archive reaches an open page, and a done
 * item's Undo goes with it, is tests/timeline/archived.spec.ts's.
 */

import { Fragment } from 'react';
import { expect, test } from 'vitest';
import { blockIn } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, confirmation, item, option, prose } from '@/testing/timeline';

test('stands every close disabled until Bring back', async () => {
  const id = own('archived');
  const review = item({ id: `${id} review`, kind: 'review', title: 'The plan', body: [prose('Read the plan through.')], word_count: 4, read_minutes: 1 });
  const items = [
    item({ id: `${id} decision`, body: [{ type: 'block', block: block({ options: [option('Dome'), option('Tunnel')] }) }] }),
    item({ id: `${id} question`, kind: 'question', title: 'Which lake?', body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }] }),
    item({ id: `${id} action`, kind: 'action', title: 'Pay the deposit', body: [{ type: 'block', block: block({ id: 'A1', kind: 'action' }) }] }),
    item({ id: `${id} confirmation`, kind: 'confirmation', title: 'Book it?', body: [{ type: 'block', block: confirmation({ proposal: 'Book the site' }) }] }),
    item({ id: `${id} notice`, kind: 'notice', title: 'News', body: [prose('The site opens in May.')] }),
    review,
    item({ id: `${id} document`, kind: 'document', title: 'Packing', body: [prose('Pack the tent.')], word_count: 3, read_minutes: 1 }),
  ];
  const timeline = (archived: boolean) => (
    <OnTimeline archived={archived}>
      {items.map((each) => (
        <Fragment key={each.id}>{drawn(each)}</Fragment>
      ))}
    </OnTimeline>
  );
  const screen = await mount(timeline(true));
  const at = (kind: string) => screen.css(`[data-item-id="${id} ${kind}"]`);
  const [decision, question, action, push] = ['decision', 'question', 'action', 'confirmation'].map((kind) => blockIn(at(kind).getByTestId('timeline.block')));
  const closes = [
    decision.option('Dome'),
    question.field,
    question.send,
    action.paste,
    action.done,
    push.yes,
    push.no,
    at('notice').getByTestId('timeline.item.read'),
    at('review').getByTestId('timeline.item.reviewed'),
    at('document').getByTestId('timeline.item.send'),
  ];
  for (const close of closes) await expect.element(close).toBeDisabled();

  await screen.rerender(timeline(false));
  // The question's Send waits for words; the rest take a click at once.
  await question.field.fill('North');
  for (const close of closes) await expect.element(close).toBeEnabled();
  await screen.unmount();

  const { root } = await sheetOf({ data: documentOf(review), project: { archived: true } });
  await expect.element(root.getByTestId('overlay.reviewed')).toBeDisabled();
});
