/**
 * The project's own documents at the top of the panel's Documents tab (F37.4, F129.4, F169.4): the
 * project document, the handbook right under it and the journal right under that, each named by its
 * title, or by what it is until its text gives one; a draft has no row for any of them. What each
 * row opens is tests/projects/doc-tabs.spec.ts's and, on a phone, phone-views.spec.ts's beside it;
 * the lists under them are documents-lists.browser.test.tsx's.
 */

import type { ComponentProps } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { DocumentsList } from '@/components/panel/documents-list';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, InProject } from '@/testing/on-timeline';

type Given = Omit<ComponentProps<typeof DocumentsList>, 'lists'>;

const listed = (given: Given) =>
  mount(
    <InProject>
      <div className="panel-body">
        <DocumentsList {...given} lists={{ batches: [], documents: [] }} />
      </div>
    </InProject>,
  );

test.each([
  { where: 'off a phone', width: 1280, height: 720 },
  { where: 'on a phone', width: 390, height: 844 },
])('lists the project document, the handbook right under it and the journal right under that, each by its title over what it is, $where', async ({ width, height }) => {
  await page.viewport(width, height);
  const screen = await listed({ draft: false, titles: { projectDocument: 'The camping trip', handbook: 'How we travel', journal: 'How the runs go' } });
  const rows = screen.css('.doc-row');

  await expect.element(rows).toHaveLength(3);
  expect(rows.elements().map((row) => row.getAttribute('data-testid'))).toEqual(['panel.project-document', 'panel.handbook', 'panel.journal']);
  expect(rows.elements().map((row) => row.getAttribute('href'))).toEqual(['project', 'handbook', 'journal'].map((path) => `${AT_PROJECT}/${path}`));
  expect(textsOf(screen.getByTestId('panel.row.title'))).toEqual(['The camping trip', 'How we travel', 'How the runs go']);
  expect(textsOf(screen.getByTestId('panel.row.sub'))).toEqual(['Project document', 'Handbook', 'Journal']);
  const [first, second, third] = [0, 1, 2].map((index) => boxOf(rows.nth(index)));
  expect(second.top).toBeCloseTo(first.bottom, 0);
  expect(third.top).toBeCloseTo(second.bottom, 0);
});

test('names the handbook and the journal by what each is while it has no title, as both are born', async () => {
  const screen = await listed({ draft: false, titles: { projectDocument: 'The camping trip', handbook: null, journal: null } });
  await expect.element(screen.css('.doc-row')).toHaveLength(3);
  expect(textsOf(screen.getByTestId('panel.row.title'))).toEqual(['The camping trip', 'Handbook', 'Journal']);
});

test('has no row for any of them on a draft, its attachments alone', async () => {
  const screen = await listed({ draft: true, titles: { projectDocument: 'The camping trip', handbook: null, journal: null } });
  await expect.element(screen.getByTestId('panel.attachments.none')).toBeVisible();
  expect(textsOf(screen.css('h3'))).toEqual(['Attachments']);
  expect(screen.css('.doc-row').query()).toBeNull();
});
