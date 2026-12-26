/** A project's timeline, its feed on a read the test builds, in the stage it fills under the project's head; the stage is as high as the window. */

import type { ComponentProps } from 'react';
import { Feed, type FeedProps } from '@/components/timeline/timeline';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { writes } from '@/testing/writes';

interface Given extends Partial<FeedProps> {
  data: FeedProps['data'];
  /** What the project's screens hand down around it. */
  project?: Omit<ComponentProps<typeof InProject>, 'children'>;
}

const feed = ({ project, ...given }: Given) => (
  <InProject {...project}>
    <div className="flex h-window flex-col">
      <div className="stage">
        <Feed reading={false} readAgain={() => Promise.resolve()} muted={false} writes={writes()} address={null} inert={false} {...given} />
      </div>
    </div>
  </InProject>
);

/** The feed by its parts, an item's box by the item's id, and how far the feed stands from its end, in the page's pixels. */
export async function feedOf(given: Given, around?: Parameters<typeof mount>[1]) {
  const screen = await mount(feed(given), around);
  const root = screen.getByTestId('timeline');
  return {
    screen,
    root,
    /** Draws it again, what changed over what it was given: the next read, an address. */
    redraw: (next: Partial<Given>) => screen.rerender(feed({ ...given, ...next })),
    item: (id: string) => screen.css(`.feed-inner > [data-item-id="${id}"]`),
    scrollTop: () => root.element().scrollTop,
    fromEnd: () => {
      const { scrollHeight, scrollTop, clientHeight } = root.element();
      return scrollHeight - scrollTop - clientHeight;
    },
  };
}
