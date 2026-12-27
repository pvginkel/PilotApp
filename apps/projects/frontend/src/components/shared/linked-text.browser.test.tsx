/**
 * A link in text (F91): the colour of the text around it, underlined under the mouse, a link and the
 * span that stands for one inside a link or a button alike. What links, and where to, is links.test.ts's.
 */

import { expect, test } from 'vitest';
import { LinkedText } from '@/components/shared/linked-text';
import { linker } from '@/lib/links';
import { mount } from '@/testing/mount';

const REPOS = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: null, environment_link_base_url: null, environments: [] });

for (const nested of [false, true]) {
  test(`A link ${nested ? 'nested in a button ' : ''}has the colour of the text around it and underlines under the mouse`, async () => {
    const words = <LinkedText text="Port pvginkel/Example" nested={nested} />;
    const screen = await mount(
      <p className="text-muted-foreground" data-testid="around">
        {nested ? (
          <button type="button" className="btn btn-primary">
            {words}
          </button>
        ) : (
          words
        )}
      </p>,
      { link: REPOS },
    );
    const link = screen.getByRole('link', { name: 'pvginkel/Example' });
    await expect.element(link).toBeVisible();
    const style = () => getComputedStyle(link.element());
    expect(style().color).toBe(getComputedStyle(link.element().parentElement!).color);
    expect(style().textDecorationLine).toBe('none');
    await link.hover();
    await expect.poll(() => style().textDecorationLine).toBe('underline');
  });
}
