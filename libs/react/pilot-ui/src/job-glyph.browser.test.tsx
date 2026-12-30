/**
 * The mark of a button that starts Pilot's work (F59.3), under the mouse: it takes the icon's place while the
 * button takes a press, and gives it back. That a phone shows none is busy-icon.touch.test.tsx's.
 */

import { expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { Play } from 'lucide-react';
import { CutGlyph, PLAY, StartsWork } from './job-glyph';

const icon = (
  <StartsWork>
    <Play className="icon" aria-hidden="true" />
  </StartsWork>
);

/** Which of the two shows. */
const shown = (button: Locator) =>
  ['.lucide-play', '.job-glyph'].filter((each) => getComputedStyle(button.element().querySelector(each)!).display !== 'none');

test('under the mouse the icon gives way to the mark, in its own colour and size, and comes back', async () => {
  const resume = (await render(<button type="button" className="btn btn-primary">{icon}Resume</button>)).getByRole('button');
  expect(shown(resume)).toEqual(['.lucide-play']);
  const { width } = resume.element().getBoundingClientRect();
  await resume.hover();
  await expect.poll(() => shown(resume)).toEqual(['.job-glyph']);
  expect(resume.element().getBoundingClientRect().width).toBe(width);
  expect(getComputedStyle(resume.css('.job-glyph').element()).stroke).toBe(getComputedStyle(resume.element()).color);
  await userEvent.unhover(resume);
  await expect.poll(() => shown(resume)).toEqual(['.lucide-play']);
});

test('a button that takes no press keeps its icon', async () => {
  const screen = await render(
    <>
      <button type="button" className="btn" disabled>{icon}Resume</button>
      <button type="button" className="btn" aria-disabled="true">{icon}Resume</button>
    </>,
  );
  for (const each of screen.getByRole('button').all()) {
    await each.hover({ force: true });
    expect(each.element().matches(':hover')).toBe(true);
    expect(shown(each)).toEqual(['.lucide-play']);
  }
});

test('each glyph is cut out of its own base by a mask of its own', async () => {
  const screen = await render(
    <>
      <CutGlyph base={['M4 4h16']} glyph={PLAY} className="tent" />
      <CutGlyph base={['M4 8h16', 'M4 12h16']} glyph={PLAY} className="tent" />
    </>,
  );
  const glyphs = screen.css('.tent').elements();
  const masks = glyphs.map((each) => each.querySelector('mask')!.id);
  expect(new Set(masks).size).toBe(2);
  expect(glyphs.map((each) => each.querySelector('g')!.getAttribute('mask'))).toEqual(masks.map((id) => `url(#${id})`));
  expect(glyphs.map((each) => each.querySelectorAll('g > path').length)).toEqual([1, 2]);
});
