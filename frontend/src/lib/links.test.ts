/** What links in text (F91, F93), and where to. A link as a tab draws it is src/components/projects/project-tab-links.browser.test.tsx's. */

import { describe, expect, test } from 'vitest';
import { linker } from '@/lib/links';

type Settings = Parameters<typeof linker>[0];

const TRACKER = 'https://tracker.example.com/issue/{id}';
const KUBECODER = 'https://kubecoder.example.com';
const ENVIRONMENT_ID = 'pvginkel-example-1a2b3c';
const UNSET: Settings = { ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: null, environment_link_base_url: null, environments: [] };

/** What `text` links, each its words and where they go. */
const linksIn = (settings: Partial<Settings>, text: string) =>
  linker({ ...UNSET, ...settings })(text).flatMap(({ text: words, link }) => (link === undefined ? [] : [[words, link.href]]));

const opens = (id: string) => `${KUBECODER}/environments/${id}/ssh/open`;

describe('Links in text', () => {
  test('a repo, a ticket id and an environment, by its name and by its id’s form, each go to their own', () => {
    const settings = { ticket_url_template: TRACKER, environment_link_base_url: KUBECODER, environments: [{ id: 'env-1', name: 'Lab-1' }] };
    expect(linksIn(settings, `PL-7: restart Lab-1 and ${ENVIRONMENT_ID} for pvginkel/Example`)).toEqual([
      ['PL-7', 'https://tracker.example.com/issue/PL-7'],
      ['Lab-1', opens('env-1')],
      [ENVIRONMENT_ID, opens(ENVIRONMENT_ID)],
      ['pvginkel/Example', 'https://github.com/pvginkel/Example'],
    ]);
  });

  test('of two environments, one named as the other plus a hyphen suffix, the longer name links to its own', () => {
    const environments = [
      { id: 'env-1', name: 'Lab-1' },
      { id: 'env-2', name: 'Lab-1-2' },
    ];
    expect(linksIn({ environment_link_base_url: KUBECODER, environments }, 'Restart Lab-1-2')).toEqual([['Lab-1-2', opens('env-2')]]);
  });

  test('an environment name without a number links only as “the … environment”', () => {
    const settings = { environment_link_base_url: KUBECODER, environments: [{ id: 'env-3', name: 'Shed' }] };
    expect(linksIn(settings, 'Tidy the Shed environment')).toEqual([['Shed', opens('env-3')]]);
    expect(linksIn(settings, 'Shed notes')).toEqual([]);
  });

  test('with the settings unset, a ticket id and an environment show unlinked, and a repo still links', () => {
    const environments = [{ id: 'env-1', name: 'Lab-1' }];
    expect(linksIn({ environments }, `Restart Lab-1 and ${ENVIRONMENT_ID} for PL-7 on pvginkel/Example`)).toEqual([
      ['pvginkel/Example', 'https://github.com/pvginkel/Example'],
    ]);
  });
});
