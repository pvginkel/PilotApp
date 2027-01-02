/**
 * A draft's Draft tab (F46.3) as its `project.md` is read: "Empty" before its first save, then its
 * title, its prose and its asks, Pilot's dots while his turn writes it and what Create project does
 * once none does; a read that fails says so in its place, and a later read draws the draft (F113). An ask
 * gone to (F41) is at the tab's top, flashed, in a page that is hidden as that is shown, the last of two
 * also where it comes just then. What is being read keeps its place in a page hidden and shown again,
 * whatever was written above it meanwhile.
 * That a save shows live and an ask is answered into `project.md` is tests/projects/draft-panel.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { describe, expect, test } from 'vitest';
import { DraftSheet } from '@/components/panel/draft-tab';
import { ScrollingBody } from '@/components/panel/panel';
import { goToDraftBlock } from '@/hooks/use-draft-place';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { onceSized } from 'pilot-ui';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { section } from '@/testing/document';
import { draftOf, draftWrites } from '@/testing/draft';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';
import { block, prose } from '@/testing/timeline';

type Read = Pick<ComponentProps<typeof DraftSheet>, 'data' | 'error'>;

const EMPTY = 'Empty. Pilot writes the project here as you talk, and nothing is set up until you press Create project.';
const FOOT = 'Change anything in the chat. Create project hands it to Pilot, which sets it up and starts the plan.';

const tab = ({ data, error }: Read, height?: number) => (
  <InProject>
    <aside className="panel" style={{ width: 640, height }}>
      <ScrollingBody>
        <DraftSheet projectId={PROJECT_ID} data={data} error={error} writes={draftWrites()} />
      </ScrollingBody>
    </aside>
  </InProject>
);

/** The tab by its parts, drawn again on the draft's next read; `height`, the panel's. */
async function draftTab(read: Read, height?: number) {
  const screen = await mount(tab(read, height));
  const part = (name: string) => screen.getByTestId(`panel.draft.${name}`);
  return {
    screen,
    redraw: (next: Read) => screen.rerender(tab(next, height)),
    body: screen.getByTestId('panel.body'),
    root: screen.getByTestId('panel.draft'),
    title: part('title'),
    /** Its prose, part by part, but for its title. */
    prose: screen.css('.draft > .prose:not(:has([data-testid="panel.draft.title"]))'),
    blocks: screen.getByTestId('timeline.block'),
    writing: screen.getByTestId('timeline.writing'),
    foot: part('foot'),
    empty: part('empty'),
    failed: part('failed'),
  };
}

test('reads Empty before the first save, then the title, the prose and the asks, Pilot’s dots while his turn runs, and what Create project does once it ended', async () => {
  const at = await draftTab({ data: draftOf({ title: null, body: [] }), error: null });
  await expect.element(at.empty).toHaveTextContent(EMPTY);
  expect(at.root.query()).toBeNull();

  await at.redraw({ data: draftOf({ writing: true }), error: null });
  await expect.element(at.title).toHaveTextContent('Summer trip');
  expect(textsOf(at.prose)).toEqual(['A week by the lake.', 'Where do we sleep?', 'How many go?']);
  await expect.element(at.blocks).toHaveLength(2);
  expect(at.blocks.elements().map((block) => block.getAttribute('data-block-id'))).toEqual(['D1', 'Q1']);
  expect(textsOf(at.blocks.first().getByTestId('timeline.block.option'))).toEqual(['Tent', 'Cabin']);
  await expect.element(at.writing).toBeVisible();
  expect(at.foot.query()).toBeNull();
  expect(at.empty.query()).toBeNull();

  await at.redraw({ data: draftOf(), error: null });
  await expect.element(at.foot).toHaveTextContent(FOOT);
  expect(at.writing.query()).toBeNull();
});

test('says “The draft did not load” in the draft’s place while its latest read failed, and draws the draft once a later read lands', async () => {
  const read = { data: draftOf(), error: null };
  const at = await draftTab(read);
  await expect.element(at.title).toHaveTextContent('Summer trip');

  await at.redraw({ data: draftOf(), error: new Error('Refused') });
  await expect.element(at.failed).toHaveTextContent('The draft did not load.');
  expect(at.root.query()).toBeNull();
  expect(at.empty.query()).toBeNull();

  await at.redraw(read);
  await expect.element(at.title).toHaveTextContent('Summer trip');
  expect(at.failed.query()).toBeNull();
});

test('what is being read stands where it stood in a page hidden and shown again, the draft longer above it by then, and shorter', async () => {
  const lines = (count: number, of: string) => prose(Array.from({ length: count }, (_, index) => `Line ${index + 1} of ${of}.`).join('\n\n'));
  const read = (above: number): Read => ({ data: draftOf({ body: [lines(above, 'the way there'), lines(40, 'the lake')] }), error: null });
  const at = await draftTab(read(2), 260);
  const body = at.body.element();
  const under = () => boxOf(at.root.getByText('Line 9 of the lake.')).top - boxOf(at.body).top;
  const told = new Promise((scroll) => body.addEventListener('scroll', scroll, { once: true }));
  body.scrollTop = under() - 50;
  await told;
  const [stood, top] = [under(), body.scrollTop];

  await hidePage();
  await at.redraw(read(9));
  await showPage();
  expect(Math.abs(under() - stood)).toBeLessThanOrEqual(1);
  expect(body.scrollTop - top).toBeGreaterThan(100);

  await hidePage();
  await at.redraw(read(2));
  await showPage();
  expect(Math.abs(under() - stood)).toBeLessThanOrEqual(1);
  expect(Math.abs(body.scrollTop - top)).toBeLessThanOrEqual(1);
});

describe('An ask gone to', () => {
  /** The draft, longer than the panel under its last ask too. */
  const read = (over: Parameters<typeof draftOf>[0] = {}): Read => ({ data: draftOf({ body: [...draftOf().body, prose('We take the slow road. '.repeat(120))], ...over }), error: null });
  /** The draft in a low panel, how far it is scrolled, and what flashes there. */
  async function drafted(first: Read = read()) {
    const at = await draftTab(first, 260);
    return {
      ...at,
      top: () => scrolled(at.body).top,
      /** How far the heading of an ask's section stands under the tab's top. */
      under: (heading: string) => Math.round(boxOf(at.root.getByRole('heading', { name: heading })).top - boxOf(at.body).top),
      flashing: () => at.root.css('.flash').elements().map((each) => each.getAttribute('data-block-id')),
    };
  }

  test('stands at the tab’s top by its section’s heading, and as a page that was hidden is shown at the same place, the last of two alone and once', async () => {
    const inSight = await drafted();
    goToDraftBlock(PROJECT_ID, 'Q1');
    await expect.poll(inSight.flashing).toEqual(['Q1']);
    const [stood, under] = [inSight.top(), inSight.under('How many go?')];
    expect(stood).toBeGreaterThan(100);
    expect(under).toBeLessThan(100);
    await inSight.screen.unmount();

    const { redraw, top, flashing, body } = await drafted();
    await hidePage();
    for (const id of ['D1', 'Q1']) {
      goToDraftBlock(PROJECT_ID, id);
      await redraw(read());
    }
    await showPage();
    expect(top()).toBe(stood);
    await expect.poll(flashing).toEqual(['Q1']);

    body.element().scrollTo({ top: 0 });
    await hidePage();
    await redraw(read());
    await showPage();
    expect(top()).toBe(0);
  });

  /** Has the tab go to the ask in the very frame in which the page is shown, and waits for what follows of it. */
  async function goneToAsShown(at: Awaited<ReturnType<typeof drafted>>, block: string, on: Read) {
    const last = new Promise((done) =>
      onceSized(at.body.element(), () => {
        goToDraftBlock(PROJECT_ID, block);
        done(at.redraw(on));
      }),
    );
    await showPage();
    await last;
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
  }

  test('last stands there also where it comes in the very frame in which the page is shown, another gone to', async () => {
    const inSight = await drafted();
    goToDraftBlock(PROJECT_ID, 'Q1');
    await expect.poll(inSight.flashing).toEqual(['Q1']);
    const stood = inSight.top();
    await inSight.screen.unmount();

    const at = await drafted();
    await hidePage();
    goToDraftBlock(PROJECT_ID, 'D1');
    await at.redraw(read());
    await goneToAsShown(at, 'Q1', read());
    expect(at.top()).toBe(stood);
  });

  test('of a draft that comes meanwhile stands there as on a page in sight, a text kept in the field over it too', async () => {
    putUnsentText(`${PROJECT_ID}/project.md/Q1/answer`, 'Two of us,\nthe dog,\nand perhaps Ben,\nwho says on Friday.');
    const asked = read({ body: [...draftOf().body, ...section('Who cooks?', block({ id: 'Q2', kind: 'question' })), prose('We take the slow road. '.repeat(120))] });
    const inSight = await drafted(asked);
    goToDraftBlock(PROJECT_ID, 'Q2');
    await expect.poll(inSight.flashing).toEqual(['Q2']);
    const [stood, under] = [inSight.top(), inSight.under('Who cooks?')];
    await inSight.screen.unmount();

    await hidePage();
    goToDraftBlock(PROJECT_ID, 'Q2');
    const later = await drafted({ data: undefined, error: null });
    await later.redraw(asked);
    await showPage();
    // The field has its text's height a frame later, and moves the ask under it.
    await expect.poll(later.top).toBe(stood);
    expect(later.under('Who cooks?')).toBe(under);
    await later.screen.unmount();

    // So does one after which an ask was gone to that the draft doesn't hold.
    await hidePage();
    goToDraftBlock(PROJECT_ID, 'Q2');
    const other = await drafted({ data: undefined, error: null });
    await other.redraw(asked);
    await goneToAsShown(other, 'Q9', asked);
    expect(other.top()).toBe(stood);
  });

  test('that the draft lost before the page is shown, or whose draft did not load, is gone to nowhere', async () => {
    const { redraw, top, failed, flashing } = await drafted();
    await hidePage();
    goToDraftBlock(PROJECT_ID, 'Q1');
    await redraw(read());
    await redraw(read({ body: draftOf().body.slice(0, 3) }));
    await showPage();
    expect(top()).toBe(0);

    await hidePage();
    goToDraftBlock(PROJECT_ID, 'Q1');
    const last = read();
    await redraw(last);
    await redraw({ ...last, error: new Error('Refused') });
    await showPage();
    await expect.element(failed).toBeVisible();
    await redraw(last);
    expect(top()).toBe(0);
    expect(flashing()).toEqual([]);
  });
});
