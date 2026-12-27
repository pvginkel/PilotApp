/** The reply under way as it streams in (F40.4): a quote's tag still arriving, which shows nothing of itself (src/lib/chat/quotes.test.ts). */

import { expect, test } from 'vitest';
import { PhantomReply } from '@/components/chat/phantom-reply';
import { mount } from '@/testing/mount';

test('draws nothing of a quote’s tag while it streams in', async () => {
  const text = 'The sketch: <quoted_path path="attachments/2/day1/tent.md">The te';
  const screen = await mount(<PhantomReply phantom={{ index: 0, block: 'text', text, deltas: [{ at: 0, t: 0 }] }} />);
  await expect.element(screen.getByTestId('chat.phantom')).toMatchTextContent(/^The sketch:$/);
});
