/**
 * The box of Pilot's questions to a document's writer and the reply, in the document opened (F52.2):
 * its head's stamps, each question after its block's id, the reply per question where it kept the
 * headings asked for and whole where it did not, and each question awaiting it until then. The
 * document opened at the box's address goes to it, flashed, in a page that is hidden as that is shown, and
 * to the link followed last where another comes just then, as an asked block's mark in the document does, at
 * once under reduced motion. One that comes over what is being read while the page is hidden leaves that in
 * its place. The address itself, and the reply joining the open page, are tests/work/clarification.spec.ts's;
 * a heading in the reply is clarification.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { formatTime, onceSized } from 'pilot-ui';
import type { ItemDocument } from '@/hooks/use-document';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, option, prose } from '@/testing/timeline';

type Clarification = ItemDocument['clarifications'][number];

const [ASKED_AT, REPLIED_AT] = ['2026-10-20T09:00:00Z', '2026-10-20T09:05:00Z'];
const STOVE = 'Which stove does “gas” mean?';
const CHAIN = 'Does “chain” mean the lock or the tow chain?';
const WHOLE = 'It opens in April; only the ridge path stays shut until May.';

const question = (id: string, text: string, reply: string | null = null) => ({ block: id, heading: `## ${id}`, question: text, asked_at: ASKED_AT, reply });
const clarification = (over: Partial<Clarification>): Clarification => ({ asked_at: ASKED_AT, replied_at: REPLIED_AT, questions: [], reply: null, split: false, ...over });

/** The kit, Pilot having asked about its stove and its chain; long enough that only a go-to shows the box under its summary. */
const kit = (over: Partial<TimelineItem>) =>
  documentOf({
    title: 'The kit',
    summary: 'We pack for four nights by the lake, the stove and its gas, the tent and its pegs, the rope for the boat. '.repeat(12).trim(),
    body: [
      ...[
        block({ options: [option('Dome'), option('Tunnel')] }),
        block({ id: 'D2', options: [option('Gas'), option('Wood')], writer_asked: true }),
        block({ id: 'D4', options: [option('Rope'), option('Chain')], writer_asked: true }),
      ].map((each) => ({ type: 'block' as const, block: each })),
      prose('We walk the north shore to the ridge and camp below it. '.repeat(30)),
    ],
    ...over,
  });

/** The document opened in a low window, by the parts of its box and its blocks' marks. */
async function opened(given: Parameters<typeof sheetOf>[0]) {
  await page.viewport(1280, 480);
  await commands.desktopScreen();
  const { screen, block: at, redraw } = await sheetOf(given);
  const part = (name: string) => screen.getByTestId(`overlay.clarification${name}`);
  return {
    body: screen.getByTestId('overlay.body'),
    box: part('-box'),
    sections: part(''),
    head: part('.head'),
    asked: part('.question'),
    replies: part('.reply'),
    awaited: part('.awaited'),
    replied: part('.replied'),
    /** A question by its block's id, the reply and the wait under it. */
    questionOf: (id: string) => {
      const root = screen.css(`[data-testid="overlay.clarification.question"][data-block="${id}"]`);
      const within = (name: string) => root.getByTestId(`overlay.clarification.${name}`);
      return { id: within('block'), text: within('text'), reply: within('reply'), awaited: within('awaited') };
    },
    markOf: (id: string) => at(id).root.getByTestId('timeline.block.writer-asked'),
    address: screen.getByTestId('address'),
    screen,
    redraw,
  };
}

test('shows each question after its block’s id, its reply under it where the reply kept the headings asked for, under a head with both stamps; each asked block’s head carries the mark', async () => {
  const split = clarification({
    split: true,
    reply: '## D2\nThe camping stove, not the van’s.\n\n## D4\nThe tow chain.',
    questions: [question('D2', STOVE, 'The camping stove, not the van’s.'), question('D4', CHAIN, 'The tow chain.')],
  });
  const { sections, head, asked, replies, awaited, questionOf, markOf } = await opened({ data: kit({ clarifications: [split] }) });

  await expect.element(sections).toHaveLength(1);
  await expect.element(head).toHaveTextContent(`Pilot asked the writer · ${formatTime(ASKED_AT, 'stamp')} · replied ${formatTime(REPLIED_AT, 'stamp')}`);
  await expect.element(asked).toHaveLength(2);
  expect(textsOf(asked.getByTestId('overlay.clarification.block'))).toEqual(['D2', 'D4']);
  await expect.element(questionOf('D2').text).toHaveTextContent(STOVE);
  await expect.element(questionOf('D2').reply).toHaveTextContent('The camping stove, not the van’s.');
  await expect.element(questionOf('D4').text).toHaveTextContent(CHAIN);
  await expect.element(questionOf('D4').reply).toHaveTextContent('The tow chain.');
  // Each part under its question, and the reply not whole beside them.
  await expect.element(replies).toHaveLength(2);
  expect(awaited.query()).toBeNull();
  for (const id of ['D2', 'D4']) await expect.element(markOf(id)).toHaveTextContent('Pilot asked the writer');
  expect(markOf('D1').query()).toBeNull();
});

test('shows a reply that kept no headings whole, under the questions', async () => {
  const { asked, replies, questionOf } = await opened({ data: kit({ clarifications: [clarification({ reply: WHOLE, questions: [question('D2', STOVE), question('D4', CHAIN)] })] }) });

  await expect.element(questionOf('D2').text).toHaveTextContent(STOVE);
  await expect.element(asked).toHaveLength(2);
  await expect.element(replies).toHaveLength(1);
  await expect.element(replies).toHaveTextContent(WHOLE);
  expect(asked.getByTestId('overlay.clarification.reply').query()).toBeNull();
});

test('says at each question that the reply is awaited while the clarification run runs, with no reply’s stamp', async () => {
  const { awaited, replies, replied, questionOf } = await opened({
    data: kit({
      clarifications: [clarification({ replied_at: null, questions: [question('D2', STOVE)] })],
      pilots_work: { doing: 'asking_writer', work: null, pulse: true, asked_in: null },
    }),
  });

  await expect.element(questionOf('D2').text).toHaveTextContent(STOVE);
  await expect.element(questionOf('D2').awaited).toHaveTextContent('Awaiting the writer’s reply');
  await expect.element(awaited).toHaveLength(1);
  for (const none of [replies, replied]) expect(none.query()).toBeNull();
});

test('a one-ask item opened has the mark in its block’s head, its question in the box', async () => {
  const data = documentOf({
    kind: 'question',
    title: 'Where do we pitch?',
    body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', writer_asked: true }) }],
    clarifications: [clarification({ replied_at: null, questions: [question('Q1', 'Is the hill the one past the lake?')] })],
  });
  const { questionOf, markOf } = await opened({ data, box: true });
  await expect.element(questionOf('Q1').text).toHaveTextContent('Is the hill the one past the lake?');
  await expect.element(markOf('Q1')).toHaveTextContent('Pilot asked the writer');
});

describe('The document goes to the box and flashes it', () => {
  const asked = { clarifications: [clarification({ reply: WHOLE, questions: [question('D2', STOVE), question('D4', CHAIN)] })] };

  test('as it opens at the box’s address', async () => {
    const { body, box } = await opened({ data: kit(asked), box: true });
    await expect.element(box).toHaveClass('flash');
    await expect.element(box).toBeInViewport();
    expect(scrolled(body).top).toBeGreaterThan(0);
  });

  test('as a page that was hidden is shown, where it opened there meanwhile, once', async () => {
    const inSight = await opened({ data: kit(asked), box: true });
    const { top } = scrolled(inSight.body);
    await inSight.screen.unmount();

    const { body, box, redraw } = await opened({ data: kit(asked) });
    await hidePage();
    await redraw({ box: true });
    await showPage();
    expect(scrolled(body).top).toBe(top);
    await expect.element(box).toHaveClass('flash');

    body.element().scrollTo({ top: 0 });
    await hidePage();
    await redraw({ box: true });
    await showPage();
    expect(scrolled(body).top).toBe(0);

    // Gone to anew, and left again before the page is shown.
    await redraw({ box: false });
    await hidePage();
    await redraw({ box: true });
    await redraw({ box: false });
    await showPage();
    expect(scrolled(body).top).toBe(0);
  });

  test('and not a frame after it was gone to where a block’s link came as the page was shown', async () => {
    const data = kit(asked);
    const inSight = await opened({ data, block: 'D4' });
    const { top } = scrolled(inSight.body);
    await inSight.screen.unmount();

    await hidePage();
    const { body, box, redraw } = await opened({ data, box: true });
    expect(top).not.toBe(scrolled(body).top);
    const next = new Promise((done) => onceSized(body.element(), () => done(redraw({ box: false, block: 'D4' }))));
    await showPage();
    await next;
    await expect.element(box).toHaveClass('flash');
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
    expect(scrolled(body).top).toBe(top);
  });

  test('from an asked block’s mark, a button there that leads nowhere, at once under reduced motion', async () => {
    const { body, box, markOf, address } = await opened({ data: kit(asked) });
    const mark = markOf('D4');
    await expect.element(mark).not.toHaveAttribute('href');
    body.element().scrollTo({ top: body.element().scrollHeight });
    await expect.element(box).not.toBeInViewport();
    await expect.element(box).not.toHaveClass('flash');

    // Read in the press's own task: a glide would not have moved yet.
    const before = scrolled(body).top;
    (mark.element() as HTMLElement).click();
    expect(scrolled(body).top).toBeLessThan(before);
    await expect.element(box).toBeInViewport();
    await expect.element(box).toHaveClass('flash');
    await expect.element(address).toHaveTextContent('/');
  });
});

test('what is being read stands in its place as a page that was hidden is shown, the box having come over it meanwhile', async () => {
  const came = { clarifications: [clarification({ reply: WHOLE, questions: [question('D2', STOVE), question('D4', CHAIN)] })] };
  const { body, box, screen, redraw } = await opened({ data: kit({}) });
  const block = screen.css('[data-testid="timeline.block"][data-block-id="D4"]');
  const under = () => boxOf(block).top - boxOf(body).top;
  const told = new Promise((done) => body.element().addEventListener('scroll', done, { once: true }));
  body.element().scrollTop = under() - 20;
  await told;
  const [stood, { top }] = [under(), scrolled(body)];
  await hidePage();
  await redraw({ data: kit(came) });
  await showPage();
  expect(boxOf(box).height).toBeGreaterThan(50);
  expect(Math.abs(under() - stood)).toBeLessThanOrEqual(1);
  expect(scrolled(body).top - top).toBeGreaterThan(50);
});
