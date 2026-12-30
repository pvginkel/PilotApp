/**
 * An attachment's head (F28.5), in its tab and on a phone in its view: its title, one line however
 * long, over "Attachment of “<item>”", never a document's, whose title takes two
 * (document-head.browser.test.tsx); an item that is no document no link there; and no foot under its
 * body. The document's link there, and the attachment opened and closed through the app, are
 * tests/timeline/attachments.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { AttachmentSheet } from '@/components/overlay/attachment-sheet';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { Opened } from '@/testing/sheet';
import { attachment, item } from '@/testing/timeline';

/** An attachment of the item, opened, by its parts. */
async function opened(title: string, on: TimelineItem, view = false) {
  const hung = attachment(title);
  const screen = await mount(
    <Opened view={view}>
      <AttachmentSheet attachmentId={hung.id} found={{ item: on, attachment: hung }} failed={false}>
        The dome is lighter.
      </AttachmentSheet>
    </Opened>,
  );
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  return { title: part('title'), sub: part('sub'), body: part('body'), foot: part('foot'), documentLink: part('document-link') };
}

test.each([
  { where: 'in its tab', phone: false },
  { where: 'on a phone, in its view', phone: true },
])('its title is one line $where, a long one cut with an ellipsis, over what it hangs on', async ({ phone }) => {
  if (phone) await page.viewport(390, 844);
  const long = `Survey notes ${Array.from({ length: 25 }, (_, index) => `word${index}`).join(' ')}`;
  const { title, sub } = await opened(long, item({ kind: 'document', title: 'The trip' }), phone);

  await expect.element(title).toHaveTextContent(long);
  await expect.element(title).toHaveAttribute('title', long);
  const { clientHeight, scrollWidth, clientWidth } = title.element();
  const { textOverflow, lineHeight } = getComputedStyle(title.element());
  expect(textOverflow).toBe('ellipsis');
  expect(Math.round(clientHeight / parseFloat(lineHeight))).toBe(1);
  expect(scrollWidth).toBeGreaterThan(clientWidth);
  await expect.element(sub).toHaveTextContent('Attachment of “The trip”');
  expect(boxOf(sub).top).toBeGreaterThanOrEqual(boxOf(title).bottom - 1);
});

test('one of an item that is no document names it with no link, and has no foot', async () => {
  const { title, sub, body, foot, documentLink } = await opened('Tent notes', item({ kind: 'decision', title: 'Which tent?' }));
  await expect.element(title).toHaveTextContent('Tent notes');
  await expect.element(sub).toHaveTextContent('Attachment of “Which tent?”');
  await expect.element(body).toHaveTextContent('The dome is lighter.');
  for (const none of [documentLink, foot]) expect(none.query()).toBeNull();
});
