/**
 * An attachment that is read as text, as its body shows it (F28.5): Markdown as a read-only
 * document, its front matter left out and its fenced asks plain code; an SVG as an image, which runs
 * no script; other text in a monospace block. Which type is shown how is attachment-view.test.ts's.
 */

import { expect, test } from 'vitest';
import { AttachmentText, type TextView } from '@/components/overlay/attachment-text';
import { mount } from '@/testing/mount';

async function shown(view: TextView, text: string) {
  const screen = await mount(
    <div className="attachment-view">
      <AttachmentText read={{ data: text, error: null }} title="Tent notes" view={view} />
    </div>,
  );
  return {
    prose: screen.css('.prose'),
    blocks: screen.getByTestId('timeline.block'),
    image: screen.getByTestId('overlay.attachment.image'),
    text: screen.getByTestId('overlay.attachment.text'),
  };
}

test('a Markdown file is a read-only document, its front matter left out, its fenced ask plain code', async () => {
  const { prose, blocks } = await shown(
    'markdown',
    '---\ntitle: Tent notes\nauthor: invented\n---\n# The tents we looked at\n\nThe dome is lighter.\n\n```decision id=D9\noptions:\n  - Dome\n```\n',
  );
  await expect.element(prose.css('h1')).toHaveTextContent('The tents we looked at');
  await expect.element(prose).toMatchTextContent('The dome is lighter.');
  await expect.element(prose).not.toMatchTextContent('author: invented');
  expect(prose.css('pre code').element().textContent).toBe('options:\n  - Dome\n');
  expect(blocks.query()).toBeNull();
});

test('an SVG is an image that runs no script', async () => {
  const { image } = await shown(
    'svg',
    '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"><script>window.svgRan = true</script><rect width="20" height="10" fill="teal"/></svg>',
  );
  await expect.element(image).toHaveAttribute('src', expect.stringMatching(/^data:image\/svg\+xml;/));
  await expect.poll(() => (image.element() as HTMLImageElement).naturalWidth).toBe(20);
  expect((window as Window & { svgRan?: boolean }).svgRan).toBeUndefined();
});

test('plain text stands as written in a monospace block', async () => {
  const log = 'started\n  pitched the tent\nfinished\n';
  const { text } = await shown('text', log);
  expect(text.element().textContent).toBe(log);
  expect(getComputedStyle(text.element()).fontFamily).toContain('monospace');
});
