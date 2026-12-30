/**
 * A draft's Draft tab (F46.3) as its `project.md` is read: "Empty" before its first save, then its
 * title, its prose and its asks, Pilot's dots while his turn writes it and what Create project does
 * once none does; a read that fails says so in its place, and a later read draws the draft (F113).
 * That a save shows live and an ask is answered into `project.md` is tests/projects/draft-panel.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test } from 'vitest';
import { DraftSheet } from '@/components/panel/draft-tab';
import { ScrollingBody } from '@/components/panel/panel';
import { textsOf } from 'pilot-ui/testing/boxes';
import { draftOf, draftWrites } from '@/testing/draft';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';

type Read = Pick<ComponentProps<typeof DraftSheet>, 'data' | 'error'>;

const EMPTY = 'Empty. Pilot writes the project here as you talk, and nothing is set up until you press Create project.';
const FOOT = 'Change anything in the chat. Create project hands it to Pilot, which sets it up and starts the plan.';

const tab = ({ data, error }: Read) => (
  <InProject>
    <aside className="panel" style={{ width: 640 }}>
      <ScrollingBody>
        <DraftSheet projectId={PROJECT_ID} data={data} error={error} writes={draftWrites()} />
      </ScrollingBody>
    </aside>
  </InProject>
);

/** The tab by its parts, drawn again on the draft's next read. */
async function draftTab(read: Read) {
  const screen = await mount(tab(read));
  const part = (name: string) => screen.getByTestId(`panel.draft.${name}`);
  return {
    redraw: (next: Read) => screen.rerender(tab(next)),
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
