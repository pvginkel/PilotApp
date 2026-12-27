/** Where a block was sent, as it reads it (F31.4). */

import { describe, expect, test } from 'vitest';
import { Deferral } from '@/components/timeline/said';
import { DEFERRED } from '@/hooks/use-timeline';
import { mount } from '@/testing/mount';
import { block } from '@/testing/timeline';

describe('A deferred block', () => {
  test.for([
    { to: 'plan', title: null, reads: "the project's end" },
    { to: 'ship', title: 'Ship it', reads: 'Ship it' },
  ])('sent to `$to` reads “Deferred to $reads”', async ({ to, title, reads }) => {
    const screen = await mount(<Deferral block={block({ answer: DEFERRED, deferral: { to, title } })} />);
    await expect.element(screen.css('.said')).toHaveTextContent(`Deferred to ${reads}`);
    await expect.element(screen.css('.said em')).toHaveTextContent(reads);
  });
});
