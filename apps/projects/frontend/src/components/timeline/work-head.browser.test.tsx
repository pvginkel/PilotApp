/**
 * An open work item's head as its run stands (F26.1, F12): the env chip once its start has one, the
 * environment's name in words that go nowhere though environments link in text, its full name its
 * tooltip; a pulse from its start, 8px from what stands before it; and the running time beside it once
 * its run began. On a phone it has no chip up to 600px wide, where it would be its icon alone, and its
 * name from 600px. That a start brings them to the open page is tests/work/timeline.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { linker } from '@/lib/links';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { boxOfItem } from '@/testing/item-box';
import { item, work } from '@/testing/timeline';

type Work = NonNullable<TimelineItem['work']>;

const NAME = 'example-1';
/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;
/** What links in text: the environment, by its name. */
const link = linker({
  ticket_id_pattern: '[A-Z]+-\\d+',
  ticket_url_template: 'https://tracker.example.com/issue/{id}',
  environment_link_base_url: 'https://kubecoder.example.com',
  environments: [{ id: 'env-1', name: NAME }],
});

const surveying = (session: Work) => item({ kind: 'work', form: 'work', title: `Surveying the stylesheets on ${NAME}`, work: session });

/** The work item by the parts of its head, its environment linking in text. */
async function headed(session: Work) {
  const { screen, redraw, kind, title, head } = await boxOfItem(surveying(session), {}, { link });
  const part = (name: string) => screen.getByTestId(`timeline.work.${name}`);
  return {
    now: (next: Work) => redraw(surveying(next)),
    kind,
    title,
    placed: head.getByTestId('timeline.item.time'),
    chip: part('environment'),
    icon: part('environment.icon'),
    live: part('live'),
    pulse: part('live').css('.pulse'),
    running: part('running'),
  };
}

test('has the env chip once its start has an environment, its name going nowhere, a pulse 8px from it, and the running time once its run began', async () => {
  stopClock(Date.parse('2026-10-20T09:00:00Z'));
  const { now, kind, title, chip, icon, live, pulse, running } = await headed(work({ state: 'starting', environment: null, started_at: null }));
  await expect.element(kind).toHaveTextContent('Work');
  await expect.element(pulse).toBeVisible();
  expect(chip.query()).toBeNull();

  await now(work({ state: 'starting', started_at: null }));
  await expect.element(chip).toHaveTextContent(NAME);
  // Words that go nowhere, though the name links in the title: the full name their tooltip.
  await expect.element(title.getByRole('link', { name: NAME })).toBeVisible();
  await expect.element(chip).toHaveAttribute('title', NAME);
  expect(chip.css('a, [role="link"]').query()).toBeNull();
  // Its icon's button is the phone's alone.
  await expect.element(icon).not.toBeVisible();
  await expect.element(pulse).toBeVisible();
  expect(running.query()).toBeNull();

  await now(work());
  await expect.element(running).toHaveTextContent('0m');
  await expect.element(running).toHaveAccessibleName('Running for 0m');
  await expect.element(running).toHaveAttribute('title', 'Running for 0m');
  expect(boxOf(pulse).left - boxOf(chip).right).toBeCloseTo(8, 0);

  // Held by the pause before its take, it has neither.
  await now(work({ state: 'held', held_reason: 'paused', environment: null, started_at: null }));
  expect(live.query()).toBeNull();
  expect(chip.query()).toBeNull();
});

test('on a phone has no env chip up to 600px wide, where it would be its icon alone, and its name from 600px, going nowhere, the pulse 8px from what comes before it', async () => {
  await page.viewport(390, 844);
  const { placed, chip, icon, live, pulse } = await headed(work());
  await expect.element(live).toBeVisible();
  await expect.element(chip).not.toBeVisible();
  // From the time it was placed.
  expect(boxOf(pulse).left - boxOf(placed).right).toBeCloseTo(8 * PHONE_ZOOM, 0);

  // A phone on its side, past 600px: the name, the pulse 8px from it.
  await page.viewport(844, 390);
  await expect.element(chip).toBeVisible();
  await expect.element(chip.css('.chip-label')).toHaveTextContent(NAME);
  await expect.element(icon).not.toBeVisible();
  expect(chip.css('a, [role="link"]').query()).toBeNull();
  await expect.poll(() => boxOf(pulse).left - boxOf(chip).right).toBeCloseTo(8 * PHONE_ZOOM, 0);
});
