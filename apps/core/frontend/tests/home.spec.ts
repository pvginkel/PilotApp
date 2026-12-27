/** Core's one page, as it is served: it says which app it is, and needs no backend to say so. */

import { expect, test } from './support/fixtures';

test('Core’s page says Core and calls no API', { tag: '@platform' }, async ({ page }) => {
  const asked: string[] = [];
  page.on('request', request => asked.push(new URL(request.url()).pathname));

  await page.goto('/', { waitUntil: 'networkidle' });

  await expect(page.getByRole('heading')).toHaveText('Core');
  expect(asked).toContain('/');
  expect(asked.filter(path => path.startsWith('/api/'))).toEqual([]);
});
