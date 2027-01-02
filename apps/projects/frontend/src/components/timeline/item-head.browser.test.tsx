/**
 * An open item's head (F12), drawn in its item's box: its kind, its time, a confirmation's auto
 * pilot mark (F4.4), Pilot's job on it (F59.1), its chips (F10.1, F107), the link icon and Discuss
 * (F187.2) and an action's copy (D7), off a phone and on one (F98.3), where it wraps with no row
 * ending on a dot.
 */

import type { ReactNode } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { Markdown } from '@/components/shared/markdown';
import { DebriefNotice } from '@/components/timeline/debrief-notice';
import type { useFolds } from '@/components/timeline/fold';
import { Edited, ItemHead } from '@/components/timeline/item-head';
import type { Block, BodyPart, TimelineItem } from '@/hooks/use-timeline';
import { cn } from '@/lib/utils';
import { boxOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { computedColour } from 'pilot-ui/testing/colours';
import { mount, newToasts } from '@/testing/mount';
import { AT_PROJECT, BEN, OnTimeline } from '@/testing/on-timeline';
import { block, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Reason = NonNullable<Block['because']>;
type Folds = NonNullable<ReturnType<typeof useFolds>>;

const JOB = '00000000-0000-4000-8000-0000000000b1';

const prose = (markdown: string): BodyPart => ({ type: 'prose', markdown, section: null });
const ask = (over: Partial<Block>): BodyPart => ({ type: 'block', block: block(over) });
const reason = (code: string, asks_under_autopilot: boolean): Reason => ({ code, name: code, description: code, asks_under_autopilot });

/** The item's box as the timeline draws it, its head and what stands under it in its body. */
function Box({ which, children }: { which: TimelineItem; children: ReactNode }) {
  return (
    <article className={cn('item open', which.kind === 'confirmation' && 'confirm', which.urgent && 'urgent')} data-kind={which.kind} data-testid={`box.${which.kind}`}>
      <div className="item-body">{children}</div>
    </article>
  );
}

/** What a head shows, by the parts the tests look at. */
const partsOf = (within: Locator | Awaited<ReturnType<typeof mount>>) => ({
  head: within.getByTestId('timeline.item.head'),
  kind: within.getByTestId('timeline.item.kind'),
  time: within.getByTestId('timeline.item.time'),
  mark: within.getByTestId('timeline.item.autopilot-mark'),
  job: within.getByTestId('timeline.job'),
  why: within.getByTestId('timeline.item.why'),
  urgent: within.getByTestId('timeline.item.urgent'),
  forUser: within.getByTestId('timeline.item.for'),
  edited: within.getByTestId('timeline.item.edited'),
  link: within.getByTestId('timeline.item.link'),
  discuss: within.getByTestId('timeline.item.discuss'),
  copy: within.getByTestId('timeline.item.copy'),
});

/** How many of the head's dots end a row: with nothing of the part after them on their row, to their right. */
function dotsEndingARow(head: Locator): number {
  const dots = head.css('.sep').elements();
  expect(dots.length).toBeGreaterThan(0);
  return dots.filter((dot) => {
    const after = document.createRange();
    after.selectNodeContents(dot.nextElementSibling!);
    const [at, part] = [dot.getBoundingClientRect(), after.getClientRects()[0]];
    return !(part.left >= at.right && part.top < at.bottom && part.bottom > at.top);
  }).length;
}

const middle = (locator: Locator) => boxOf(locator).top + boxOf(locator).height / 2;

describe('An open item', () => {
  test('heads with its kind’s icon and label and the time it was placed, the full stamp its tooltip', async () => {
    const cases: [TimelineItem, string, string][] = [
      [item({ kind: 'decision' }), 'Decision', 'lucide-message-circle-question'],
      [item({ kind: 'confirmation' }), 'Confirm', 'lucide-shield'],
      [item({ kind: 'question' }), 'Question', 'lucide-message-circle-question'],
      [item({ kind: 'action' }), 'Action', 'lucide-hand'],
      [item({ kind: 'notice' }), 'Notice', 'lucide-info'],
      [item({ kind: 'review' }), 'Review', 'lucide-book-open'],
      // A document carries its most common block's icon.
      [
        item({ kind: 'document', body: [ask({ id: 'A1', kind: 'action' }), ask({ id: 'A2', kind: 'action' }), ask({ id: 'D1' })] }),
        'Document · 3',
        'lucide-hand',
      ],
    ];
    const screen = await mount(
      <OnTimeline>
        {cases.map(([which]) => (
          <Box key={which.kind} which={which}>
            <ItemHead item={which} onRetry={writes().retry} />
          </Box>
        ))}
      </OnTimeline>,
    );

    for (const [{ kind }, label, icon] of cases) {
      const head = partsOf(screen.getByTestId(`box.${kind}`));
      await expect.element(head.kind).toHaveTextContent(label);
      await expect.element(head.kind.css('svg')).toHaveClass(icon);
      await expect.element(head.time).toHaveTextContent('11:00');
      await expect.element(head.time).toHaveAttribute('title', expect.stringMatching(/^Tuesday,? 20 October 2026 .*11:00:00/));
      await expect.element(head.urgent).not.toBeInTheDocument();
      await expect.element(head.forUser).not.toBeInTheDocument();
    }
  });

  test('carries the Urgent chip when urgent, and “for <user>” when it is for the other person', async () => {
    const [storm, bike] = [item({ kind: 'notice', urgent: true }), item({ kind: 'review', for_user: BEN })];
    const screen = await mount(
      <OnTimeline>
        {[storm, bike].map((which) => (
          <Box key={which.kind} which={which}>
            <ItemHead item={which} onRetry={writes().retry} />
          </Box>
        ))}
      </OnTimeline>,
    );
    const [urgent, hers] = [storm, bike].map(({ kind }) => partsOf(screen.getByTestId(`box.${kind}`)));

    await expect.element(urgent.urgent).toHaveTextContent('Urgent');
    await expect.element(urgent.forUser).not.toBeInTheDocument();
    await expect.element(hers.forUser).toHaveTextContent('for Ben Example');
    await expect.element(hers.urgent).not.toBeInTheDocument();
    // Off a phone the chip stands in the head's line, its icon the phone's alone.
    await expect.element(hers.forUser.css('svg')).not.toBeVisible();
    expect(Math.abs(middle(hers.forUser) - middle(hers.kind))).toBeLessThan(2);
  });

  test('keeps Urgent’s word and Edited’s on a wide window, with no pencil', async () => {
    const trip = item({ kind: 'document', urgent: true, edited_at: '2026-10-20T09:20:00Z' });
    const screen = await mount(
      <OnTimeline>
        <Box which={trip}>
          <ItemHead item={trip} onRetry={writes().retry}>
            <Edited at={trip.edited_at!} />
          </ItemHead>
        </Box>
      </OnTimeline>,
    );
    const { edited, urgent } = partsOf(screen);

    await expect.element(edited).toBeVisible();
    await expect.element(urgent.css('.chip-label')).toBeVisible();
    await expect.element(edited.css('.edited-label')).toBeVisible();
    await expect.element(edited.css('.edited-icon')).not.toBeVisible();
    // Neither word is the one box of a pixel a phone leaves of it.
    for (const word of [urgent.css('.chip-label'), edited.css('.edited-label')]) expect(boxOf(word).width).toBeGreaterThan(20);
  });
});

test('the auto pilot mark stands in a confirmation card’s head after the time and its dot, before the why-label, in the time’s grey', async () => {
  const release = item({ kind: 'confirmation', title: 'Ship 1.2?' });
  const cases = [
    { because: 'auto-pilot-off', mayTake: true },
    { because: 'rider', mayTake: true },
    { because: 'irreversible', mayTake: false },
    { because: 'standing-grant', mayTake: false },
  ];
  const screen = await mount(
    <OnTimeline>
      {cases.map(({ because, mayTake }) => (
        <Box key={because} which={release}>
          <ItemHead item={release} onRetry={writes().retry} because={reason(because, !mayTake)} mayTake={mayTake} />
        </Box>
      ))}
    </OnTimeline>,
  );
  const cards = screen.getByTestId('box.confirmation');
  await expect.element(cards).toHaveLength(cases.length);

  for (const [index, { mayTake }] of cases.entries()) {
    const { head, time, mark, why } = partsOf(cards.nth(index));
    await expect.element(why).toBeVisible();
    if (!mayTake) {
      await expect.element(mark).not.toBeInTheDocument();
      await expect.element(head.css('.sep')).toHaveLength(2);
      continue;
    }
    await expect.element(mark).toBeVisible();
    await expect.element(mark).toHaveAttribute('title', 'Auto pilot will handle this for you');

    // The mark's icon: Pilot's mark, masked by a cut-out its own mask defines, and the filled bolt.
    const icon = mark.css('svg');
    await expect.element(icon).toHaveLength(1);
    const masked = icon.element().querySelector('g[mask]')!;
    const mask = /^url\(#(.+)\)$/.exec(masked.getAttribute('mask')!)![1];
    expect(document.querySelectorAll(`mask[id="${mask}"]`)).toHaveLength(1);
    expect(icon.element().querySelector(`mask[id="${mask}"]`)).not.toBeNull();
    expect(masked.querySelectorAll('path')).toHaveLength(3);
    expect(icon.element().querySelector(':scope > path')!.getAttribute('fill')).toBe('currentColor');

    const { cursor, color } = getComputedStyle(mark.element());
    expect(cursor).toBe('help');
    expect(color).toBe(getComputedStyle(time.element()).color);
    expect([boxOf(icon).width, boxOf(icon).height]).toEqual([13.5, 13.5]);

    expect(boxOf(mark).left).toBeGreaterThan(boxOf(time).right);
    expect(boxOf(why).left).toBeGreaterThan(boxOf(mark).right);
    expect(head.css('.sep').elements().map((sep) => getComputedStyle(sep).opacity)).toEqual(['0.75', '0.75', '0.75']);
  }
});

describe('Its kind on the timeline', () => {
  const foldsOf = (over: Partial<Folds> = {}): Folds => ({
    fold: vi.fn(),
    unfold: vi.fn(),
    archived: false,
    pressedOn: () => false,
    busy: () => false,
    ...over,
  });

  test('has the spinner in its icon while its fold waits, the kind left enabled', async () => {
    const lake = item({ kind: 'question', title: 'Which lake?' });
    const drawn = (busy: boolean) => (
      <OnTimeline folds={foldsOf({ busy: (id) => busy && id === lake.id })}>
        <Box which={lake}>
          <ItemHead item={lake} onRetry={writes().retry} />
        </Box>
      </OnTimeline>
    );
    const screen = await mount(drawn(true));
    const { kind } = partsOf(screen);

    await expect.element(kind.css('.lucide-loader-circle')).toBeVisible();
    await expect.element(kind.css('.lucide-message-circle-question')).not.toBeInTheDocument();
    await expect.element(kind).toBeEnabled();

    await screen.rerender(drawn(false));
    await expect.element(kind.css('.lucide-loader-circle')).not.toBeInTheDocument();
    await expect.element(kind.css('.lucide-message-circle-question')).toBeVisible();
  });

  test('folds a debrief’s notice as any item, and its Discuss quotes it by its link', async () => {
    const notice = item({
      kind: 'debrief_notice',
      form: 'debrief_notice',
      title: 'Debrief · Slice 058 · The search page',
      debriefs: [{ id: JOB, title: 'Running slice 058', debrief: 'It went well.', ended_at: '2026-10-20T09:00:00Z', stage_time: 30, notable: 'It cost a round **again**.' }],
    });
    const folds = foldsOf();
    const discuss = vi.fn();
    const screen = await mount(
      <OnTimeline folds={folds} discuss={discuss}>
        <Box which={notice}>
          <DebriefNotice item={notice} onRetry={writes().retry}>{null}</DebriefNotice>
        </Box>
      </OnTimeline>,
    );
    const head = partsOf(screen);

    await expect.element(head.kind).toHaveAttribute('title', 'Fold, for everyone');
    await expect.element(head.kind).toHaveAttribute('aria-expanded', 'true');
    await head.kind.click();
    expect(vi.mocked(folds.fold).mock.calls).toEqual([[notice.id]]);

    await head.head.hover();
    await head.discuss.click();
    expect(discuss.mock.calls).toEqual([[notice.link]]);
  });
});

test('Pilot’s job stands after the time: its run while it runs, on a narrow phone on the head’s second row, its dot with it, then its ended mark, shown always', async () => {
  const run = (over: Parameters<typeof work>[0]) => ({ id: JOB, title: 'Checking the card', work: work({ pilots_own: true, environment: null, ...over }) });
  const drawn = (job: TimelineItem['job']) => {
    const wait = item({ kind: 'card_wait', form: 'wait', title: 'The night shift takes the card', job });
    return (
      <OnTimeline>
        <Box which={wait}>
          <ItemHead item={wait} onRetry={writes().retry} acts={<button type="button" className="btn btn-ghost btn-sm btn-icon" aria-label="Check now" />} />
        </Box>
      </OnTimeline>
    );
  };
  const screen = await mount(drawn(null));
  const { head, time, job } = partsOf(screen);
  await expect.element(time).toBeVisible();
  await expect.element(job).not.toBeInTheDocument();

  await screen.rerender(drawn(run({ state: 'running' })));
  await expect.element(job).toHaveAttribute('data-form', 'running');
  await expect.element(job).toHaveAttribute('href', `${AT_PROJECT}/sessions/${JOB}`);
  await expect.element(screen.getByTestId('timeline.job.pulse')).toBeVisible();
  expect(boxOf(job).left).toBeGreaterThan(boxOf(time).right);
  await page.viewport(280, 653);
  await expect.poll(() => boxOf(job).top - boxOf(time).top).toBeGreaterThan(20);
  expect(dotsEndingARow(head)).toBe(0);
  await page.viewport(1280, 720);

  await screen.rerender(drawn(run({ state: 'idle' })));
  await expect.element(job).toHaveAttribute('data-form', 'ended');
  // The mouse is off the page.
  await expect.element(job).toBeVisible();
  expect(boxOf(job).left).toBeGreaterThan(boxOf(time).right);
  await job.click();
  await expect.element(screen.getByTestId('address')).toHaveTextContent(`${AT_PROJECT}/sessions/${JOB}`);
});

describe('An action’s copy', () => {
  const COMMAND = 'kc lamp on --room "hall"\nkc lamp status';
  const BEFORE = `Plug the **lamp** in, then run:\n\n\`\`\`sh\n${COMMAND}\n\`\`\``;
  const AFTER = 'Tell me what it _says_.';
  const lamp = (over: Partial<TimelineItem> = {}) =>
    item({ kind: 'action', title: 'Light the hall', body: [prose(`${BEFORE}\n\n`), ask({ id: 'A1', kind: 'action' }), prose(`\n${AFTER}\n`)], ...over });

  test('stands in its head after the link icon and Discuss, touching them, and copies its prose as Pilot wrote it, without its block, a check and a toast saying so', async () => {
    const [action, decision] = [lamp(), item({ body: [prose('Which tent?'), ask({})] })];
    const toasts = newToasts();
    const screen = await mount(
      <OnTimeline>
        {[action, decision].map((which) => (
          <Box key={which.kind} which={which}>
            <ItemHead item={which} onRetry={writes().retry} />
          </Box>
        ))}
      </OnTimeline>,
      { toasts },
    );
    const { head, copy, discuss } = partsOf(screen.getByTestId('box.action'));

    await expect.element(copy).toHaveAttribute('title', 'Copy the action’s text');
    await expect.element(copy).toHaveAccessibleName('Copy the action’s text');
    // Shown always, at the head's end, the pair left of it on the item's hover (F187.2).
    await expect.element(copy).toBeVisible();
    await expect.element(discuss).not.toBeVisible();
    const alone = boxOf(copy);
    await head.hover();
    await expect.element(discuss).toBeVisible();
    expect(boxOf(copy)).toEqual(alone);
    expect(boxOf(discuss).right).toBeCloseTo(boxOf(copy).left, 0);
    expect(boxOf(copy).top).toBeCloseTo(boxOf(discuss).top, 0);
    await expect.element(copy).toHaveAttribute('data-copy-state', 'idle');
    await expect.element(copy.css('.lucide-copy')).toBeVisible();

    stopClock();
    const copied = copies();
    await copy.click();
    await expect.element(copy).toHaveAttribute('data-copy-state', 'success');
    expect(getComputedStyle(copy.css('.lucide-check').element()).color).toBe(`rgb(${computedColour('hsl(var(--success))').join(', ')})`);
    expect(toasts.showSuccess.mock.calls).toEqual([['Action’s text copied', 'copy']]);
    expect(await copied.text()).toBe(`${BEFORE}\n\n${AFTER}`);
    await advance(1_500);
    await expect.element(copy).toHaveAttribute('data-copy-state', 'idle');
    await expect.element(copy.css('.lucide-copy')).toBeVisible();

    // Only an action's head has one.
    const other = partsOf(screen.getByTestId('box.decision'));
    await other.head.hover();
    await expect.element(other.discuss).toBeVisible();
    await expect.element(other.copy).not.toBeInTheDocument();
  });

  test('stands beside the link icon and Discuss at the end of the head’s first row on a phone, where a code block’s copy shows always, both clear of what is beside them', async () => {
    await page.viewport(390, 844);
    const action = lamp({ urgent: true, for_user: BEN });
    const screen = await mount(
      <OnTimeline>
        <Box which={action}>
          <ItemHead item={action} onRetry={writes().retry} />
          <Markdown text={BEFORE} />
        </Box>
      </OnTimeline>,
    );
    const { head, kind, copy, link, discuss } = partsOf(screen);

    await expect.element(discuss).toBeVisible();
    for (const each of [copy, link]) expect(boxOf(each).top).toBeCloseTo(boxOf(discuss).top, 0);
    expect(boxOf(copy).top).toBeCloseTo(boxOf(head).top, 0);
    expect(boxOf(copy).right).toBeCloseTo(boxOf(link).left, 0);
    expect(boxOf(link).right).toBeCloseTo(boxOf(discuss).left, 0);
    expect(boxOf(discuss).right).toBeCloseTo(boxOf(head).right, 0);
    // Every other part of the head ends before the copy.
    const ends = [...head.element().children]
      .filter((child) => !child.matches('.item-copy, .item-pair'))
      .map((child) => child.getBoundingClientRect())
      .filter((rect) => rect.width > 0)
      .map((rect) => rect.right);
    expect(ends.length).toBeGreaterThan(2);
    for (const end of ends) expect(end).toBeLessThanOrEqual(boxOf(copy).left);
    expect(boxOf(kind).top).toBeGreaterThanOrEqual(boxOf(head).top);

    const button = screen.getByTestId('prose.code.copy');
    const code = screen.css('pre');
    expect(getComputedStyle(button.element()).opacity).toBe('1');
    expect(getComputedStyle(code.element()).paddingRight).toBe('36px');
    expect(boxOf(button).left).toBeGreaterThanOrEqual(boxOf(code).right - 36);
    stopClock();
    const copied = copies();
    await button.click();
    await expect.element(button).toHaveAttribute('data-copy-state', 'success');
    expect(await copied.text()).toBe(COMMAND);
  });
});

describe('On a phone an urgent item’s head, for the other person, of every kind', () => {
  // A phone's zoom until a step is picked (pilot-ui's size.ts): a length of the page's in the window's pixels.
  const PHONE_ZOOM = 32 / 30;
  const urgent = (over: Partial<TimelineItem>) => item({ urgent: true, for_user: BEN, ...over });
  const HEADS: Record<string, TimelineItem> = {
    decision: urgent({ kind: 'decision' }),
    confirmation: urgent({ kind: 'confirmation' }),
    question: urgent({ kind: 'question' }),
    action: urgent({ kind: 'action', body: [prose('Plug it in.'), ask({ id: 'A1', kind: 'action' })] }),
    notice: urgent({ kind: 'notice' }),
    review: urgent({ kind: 'review' }),
    document: urgent({ kind: 'document', body: [ask({ id: 'A1', kind: 'action' }), ask({ id: 'A2', kind: 'action' })] }),
  };

  async function everyKind(more: TimelineItem[] = []) {
    await page.viewport(390, 844);
    const drawn = [...Object.values(HEADS), ...more];
    const screen = await mount(
      <OnTimeline>
        {drawn.map((which) => (
          <Box key={which.kind} which={which}>
            {/* A reason long enough that the head wraps before it. */}
            <ItemHead
              onRetry={writes().retry}
              item={which}
              because={which.kind === 'confirmation' ? reason('standing-grant', true) : null}
              acts={which.form === 'wait' ? <button type="button" className="btn btn-ghost btn-sm btn-icon" aria-label="Check now" /> : null}
            />
          </Box>
        ))}
      </OnTimeline>,
    );
    return new Map(drawn.map(({ kind }) => [kind, partsOf(screen.getByTestId(`box.${kind}`))]));
  }

  test('ends no row on a dot, each dot going with the part after it, a reason wider than the row wrapping behind its dot', async () => {
    const heads = await everyKind([item({ kind: 'card_wait', form: 'wait', title: 'The night shift takes the cards' })]);
    const { head, kind, why } = heads.get('confirmation')!;
    const dot = head.css('.sep').last();

    await expect.element(why).toBeVisible();
    for (const each of heads.values()) expect(dotsEndingARow(each.head)).toBe(0);
    // The reason starts the head's second row behind its dot, on one line.
    const wide = boxOf(why).height;
    expect(boxOf(dot).top).toBeGreaterThanOrEqual(boxOf(kind).bottom - 1);
    expect(boxOf(why).left).toBeGreaterThan(boxOf(dot).right);
    expect(wide).toBeCloseTo(boxOf(dot).height, 0);

    // On the narrowest phone the reason is wider than the row: it wraps behind its dot, inside the card.
    await page.viewport(280, 653);
    await expect.poll(() => boxOf(why).height).toBeGreaterThan(wide + 20);
    for (const each of heads.values()) {
      expect(dotsEndingARow(each.head)).toBe(0);
      expect(each.head.element().scrollWidth).toBeLessThanOrEqual(each.head.element().clientWidth);
    }
    expect(boxOf(why).top).toBeCloseTo(boxOf(dot).top, 0);
    expect(boxOf(why).left).toBeGreaterThan(boxOf(dot).right);
  });

  test('stands Urgent’s triangle centred on the capitals of the head’s text, as the kind’s icon, at its chip’s size', async () => {
    for (const { kind, urgent } of (await everyKind()).values()) {
      await expect.element(urgent).toBeVisible();
      const [icon, triangle] = [kind.css('.icon'), urgent.css('.icon')];
      // Level with the kind's icon, a whole number of the head's 28 px rows under it where the head wraps.
      const under = middle(triangle) - middle(icon);
      const row = 28 * PHONE_ZOOM;
      expect(Math.abs(under - row * Math.round(under / row))).toBeLessThan(0.1);
      expect(boxOf(triangle).height).toBeCloseTo(12 * PHONE_ZOOM, 1);
      expect(boxOf(triangle).width).toBeCloseTo(12 * PHONE_ZOOM, 1);
    }
  });
});
