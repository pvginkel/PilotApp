/**
 * The links in the prose of the project's own documents (F29.3): one to the project's attached
 * material, by its path in the project's folder, goes to the attachment where it hangs, at its
 * item's address; one naming no attachment is its words alone; any other opens in a new browser tab,
 * a ticket id linked still. The attachment opened from one, in a tab of its own and on a phone in a
 * view, is tests/timeline/project-documents.spec.ts's.
 */

import { expect, test } from 'vitest';
import { MaterialLink } from '@/components/overlay/material-link';
import { Markdown } from '@/components/shared/markdown';
import { linker } from '@/lib/links';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, InProject } from '@/testing/on-timeline';
import { attachment, item, timeline } from '@/testing/timeline';

const TICKETS = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/issue/{id}', environment_link_base_url: null, environments: [] });

test('a link to the project’s attached material goes to it where it hangs, the draft’s material on the opening; any other link opens in a new browser tab, a ticket id linked still, and one naming no attachment is its words alone', async () => {
  const [map, list] = [
    { ...attachment('Camp map'), batch: 2 },
    { ...attachment('Packing list'), batch: 1 },
  ];
  const data = timeline([
    // The draft's material, which Create project hangs on the opening.
    item({ id: 'opening', kind: 'opening', body: null, attachments: [list] }),
    item({ id: 'camp', kind: 'notice', title: 'The camp', attachments: [map] }),
  ]);
  const text =
    'The camp is on [the map](attachments/2/camp-map.md), what we take on [the list](./attachments/1/packing-list.md), the rest on [the site](https://example.com/site), [the old map](attachments/2/old-map.md) and in RB-12.';
  const screen = await mount(
    <InProject>
      <Markdown text={text} materialLink={(props) => <MaterialLink {...props} timeline={data} />} />
    </InProject>,
    { link: TICKETS },
  );

  await expect.element(screen.css('.prose')).toHaveTextContent('The camp is on the map, what we take on the list, the rest on the site, the old map and in RB-12.');
  expect(textsOf(screen.getByRole('link'))).toEqual(['the map', 'the list', 'the site', 'RB-12']);
  const material = screen.getByTestId('overlay.material-link');
  expect(textsOf(material)).toEqual(['the map', 'the list']);
  const hrefs = [`${AT_PROJECT}/items/camp/attachments/${map.id}`, `${AT_PROJECT}/items/opening/attachments/${list.id}`];
  for (const [index, href] of hrefs.entries()) {
    await expect.element(material.nth(index)).toHaveAttribute('href', href);
    await expect.element(material.nth(index)).not.toHaveAttribute('target');
  }
  for (const [name, href] of [
    ['the site', 'https://example.com/site'],
    ['RB-12', 'https://tracker.example.com/issue/RB-12'],
  ]) {
    const link = screen.getByRole('link', { name });
    await expect.element(link).toHaveAttribute('href', href);
    await expect.element(link).toHaveAttribute('target', '_blank');
  }
});
