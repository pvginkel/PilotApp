/**
 * Markdown as every screen draws it (F29.1): GFM, a single `~` striking nothing, its ticket ids
 * linked outside code, every link opening a new tab; its headings bold and sized by the type scale;
 * a code block under its copy, which shows under the mouse or with the keyboard's focus (F187.4); and
 * a link to the dashboard its words alone on a phone, which shows no dashboard (F160.9). A heading's
 * room where a later part of a text opens with it is item-prose.browser.test.tsx's, under timeline/, a
 * link of Pilot's own reference.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { Markdown } from '@/components/shared/markdown';
import { linker } from '@/lib/links';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { computedColour, coloursOf } from 'pilot-ui/testing/colours';
import { mount, newToasts } from '@/testing/mount';
import { headingOf, scaleOf } from '@/testing/prose';

const TICKETS = linker({
  ticket_id_pattern: '[A-Z]+-\\d+',
  ticket_url_template: 'https://tracker.example.com/issue/{id}',
  environment_link_base_url: null,
  environments: [],
});

test('Prose is GFM, a single `~` striking nothing, its ticket ids linked outside code, every link opening a new tab', async () => {
  const text = [
    'Some **bold** words and a [page](https://example.com/page).',
    '| Card | State |\n| --- | --- |\n| RB-12 | open |',
    '- one\n- ~~two~~',
    'It takes [!-~]+ before the colon and [!-~]+ after it.',
    '`RB-13` stays code.',
  ].join('\n\n');
  const screen = await mount(<Markdown text={text} />, { link: TICKETS });
  await expect.element(screen.css('strong')).toHaveTextContent('bold');
  const link = screen.getByRole('link', { name: 'page' });
  await expect.element(link).toHaveAttribute('href', 'https://example.com/page');
  await expect.element(link).toHaveAttribute('target', '_blank');
  await expect.element(screen.css('table tbody tr')).toHaveLength(1);
  await expect.element(screen.css('li')).toHaveLength(2);
  // Only a double `~` strikes text out; two single ones are drawn as written.
  expect(textsOf(screen.css('del'))).toEqual(['two']);
  expect(textsOf(screen.css('p'))).toContain('It takes [!-~]+ before the colon and [!-~]+ after it.');
  const ticket = screen.css('td').getByRole('link', { name: 'RB-12' });
  await expect.element(ticket).toHaveAttribute('href', 'https://tracker.example.com/issue/RB-12');
  await expect.element(ticket).toHaveAttribute('target', '_blank');
  await expect.element(ticket).toHaveClass('mention');
  await expect.element(screen.css('code')).toHaveTextContent('RB-13');
  await expect.element(screen.css('code a')).not.toBeInTheDocument();
});

describe('A heading', () => {
  const SIZES = 'Before them.\n\n# One\n\n## Two\n\n### Three\n\n#### Four\n\n##### Five\n\n###### Six\n\nAfter them.\n';
  for (const [where, viewport] of [
    ['off a phone', { width: 1280, height: 720 }],
    ['on a phone', { width: 390, height: 844 }],
  ] as const) {
    test(`is bold and sized by the type scale: h1 to h3 its three steps over the body’s, h4 to h6 the body’s, ${where}`, async () => {
      await page.viewport(viewport.width, viewport.height);
      const screen = await mount(<Markdown text={SIZES} />);
      const [base, lg, xl, xxl] = ['--text-base', '--text-lg', '--text-xl', '--text-2xl'].map(scaleOf);
      expect(base).toBeLessThan(lg!);
      const words = getComputedStyle(screen.getByText('After them.').element());
      expect(parseFloat(words.fontSize)).toBe(base);
      expect(words.fontWeight).toBe('400');
      const headings = screen.getByRole('heading').elements().map(headingOf);
      expect(headings.map(({ size }) => size)).toEqual([xxl, xl, lg, base, base, base]);
      for (const { size, weight, above, gap } of headings) {
        expect(weight).toBe('600');
        // Each stands under the heading before it by its own space.
        expect(above).toBeGreaterThan(size);
        expect(gap).toBeGreaterThanOrEqual(above - 0.5);
      }
    });
  }
});

test('A code block’s copy stands at its top right under the mouse or with the focus, and copies its source without the newline that ends it', async () => {
  const command = 'lamp on --hall';
  const copied = copies();
  const toasts = newToasts();
  const screen = await mount(
    <article className="item open">
      <button type="button" className="btn">
        Before it
      </button>
      <div>
        <Markdown text={`Plug the lamp in.\n\n\`\`\`sh\n${command}\n\`\`\`\n`} />
      </div>
    </article>,
    { toasts },
  );
  const [code, button] = [screen.css('pre'), screen.getByTestId('prose.code.copy')];
  const opacity = () => getComputedStyle(button.element()).opacity;
  await expect.element(button).toHaveLength(1);
  // The block ends its text flush, as any text's last line does.
  expect(getComputedStyle(screen.css('.code-block').element()).marginBottom).toBe('0px');
  expect(opacity()).toBe('0');
  await code.hover();
  await expect.poll(opacity).toBe('1');
  const [block, at] = [boxOf(code), boxOf(button)];
  expect(at.top - block.top).toBeCloseTo(4, 0);
  expect(block.right - at.right).toBeCloseTo(4, 0);

  // The check stands for 1.5 s: until the clock moves, as long as the test looks at it.
  stopClock();
  await button.click();
  await expect.element(button).toHaveAttribute('data-copy-state', 'success');
  expect(coloursOf(button.css('.lucide-check').element()).text).toEqual(computedColour('hsl(var(--success))'));
  expect(await copied.text()).toBe(command);
  expect(toasts.showSuccess.mock.calls).toEqual([['Code copied', 'copy']]);

  // The keyboard's focus shows it with the mouse away.
  await userEvent.unhover(button);
  (screen.getByRole('button', { name: 'Before it' }).element() as HTMLElement).focus();
  await expect.poll(opacity).toBe('0');
  await userEvent.tab();
  await expect.element(button).toHaveFocus();
  expect(opacity()).toBe('1');
});

test('On a phone a link to the dashboard stands as its words, with no link, where another link stays one', async () => {
  const text = 'See [the week by project](#dash/t=qw&by=project&m=cost.sum&col=none) and [the guide](https://example.com/guide).';
  const screen = await mount(<Markdown text={text} />);
  await expect.element(screen.css('a')).toHaveLength(2);
  await page.viewport(390, 844);
  await expect.element(screen.css('a')).toHaveLength(1);
  await expect.element(screen.css('p')).toHaveTextContent('See the week by project and the guide.');
  await expect.element(screen.css('a')).toHaveTextContent('the guide');
  await expect.element(screen.css('a')).toHaveAttribute('href', 'https://example.com/guide');
});
