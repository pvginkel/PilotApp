/**
 * An attachment's link to its document on a phone (F98.4, P-261), in the head of its view, opened
 * from the document's: Back to it where the document's view lies under it, whether it stands there at
 * the document's address, at one of its blocks' or at its block's link, with no address gone to.
 * Which view lies under it is views-kept.browser.test.ts's, under hooks/; that Back shows the document,
 * and that the link opens its view where none lies under it, are tests/projects/phone-views.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { AttachmentTitles } from '@/components/overlay/attachment-sheet';
import { Overlay } from '@/components/overlay/overlay';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import { mount } from '@/testing/mount';
import { AT_PROJECT, InProject } from '@/testing/on-timeline';
import { attachment, item } from '@/testing/timeline';

const TRIP = item({ id: 'trip', kind: 'document', title: 'The trip', link: 'https://pilot.example.com/projects/camping/items/1-the-trip' });
const NOTES = attachment('Tent notes');
const AT_NOTES = `${AT_PROJECT}/documents/trip/attachments/${NOTES.id}`;

test.each([
  ['at its own address', 'documents/trip'],
  ['at one of its blocks', 'items/trip/blocks/A2'],
  ['at its block’s link, as a reference opens it', 'items/1-the-trip/blocks/A2-pack-the-stove'],
])('is Back to the document’s view under it, opened %s, going to no address', async (_, under) => {
  await page.viewport(390, 844);
  const back = vi.fn();
  const screen = await mount(
    <InProject>
      <div className="flex h-window flex-col">
        <PhoneViewContext value={{ back, under, scroll: 0, keep: () => undefined }}>
          <Overlay
            showing="attachment"
            titles={<AttachmentTitles item={TRIP} attachment={NOTES} document={{ documentId: TRIP.id }} />}
            foot={null}
            onClose={() => undefined}
          >
            The dome is lighter.
          </Overlay>
        </PhoneViewContext>
      </div>
    </InProject>,
    { at: AT_NOTES },
  );
  await expect.element(screen.getByTestId('overlay.sub')).toHaveTextContent('Attachment of “The trip”');
  await screen.getByTestId('overlay.document-link').click();
  expect(back).toHaveBeenCalledOnce();
  await expect.element(screen.getByTestId('address')).toHaveTextContent(AT_NOTES);
});
