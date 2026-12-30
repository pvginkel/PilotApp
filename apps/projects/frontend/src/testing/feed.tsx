/** A project's timeline, its feed on a read the test builds, in the stage it fills under the project's head; the stage is as high as the window. */

import type { ComponentProps } from 'react';
import type { Locator } from 'vitest/browser';
import { Feed, type FeedProps } from '@/components/timeline/timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { writes } from '@/testing/writes';

/** How far under the feed's top a jump leaves an item, clear of the banner; and a block, or its own section's heading (timeline.css). */
export const ITEM_MARGIN = 80;
export const BLOCK_MARGIN = 90;

/** A flash's animation: an arrival's, a jump's. */
const FLASHES = ['fresh', 'jump'];

/** Ends the flash of `box`, which the page ends by itself a second or two later. */
export function endFlash(box: Locator): void {
  const flash = box.element().getAnimations({ subtree: true }).find((each) => FLASHES.includes((each as CSSAnimation).animationName));
  if (flash === undefined) throw new Error('Nothing flashes there');
  flash.finish();
}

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
    /** Scrolls it as the reader does, on to its `scroll` event. */
    scrollTo: async (top: number) => {
      const heard = new Promise((done) => root.element().addEventListener('scroll', done, { once: true }));
      root.element().scrollTo({ top });
      await heard;
    },
    /** How far under the feed's top the top of a part of it stands, in whole pixels of the window's. */
    topOf: (part: Locator) => Math.round(boxOf(part).top - boxOf(root).top),
    fromEnd: () => {
      const { scrollHeight, scrollTop, clientHeight } = root.element();
      return scrollHeight - scrollTop - clientHeight;
    },
  };
}
