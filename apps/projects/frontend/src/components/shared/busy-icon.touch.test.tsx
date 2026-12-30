/** A button that starts Pilot's work, on a phone (F59.3): with no hover it keeps its icon. The mark that takes the icon's place under a mouse is starts-work.browser.test.tsx's, under timeline/. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { Play } from 'lucide-react';
import { BusyIcon } from '@/components/shared/busy-icon';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { tap } from 'pilot-ui/testing/touch';

test('on a phone, a button that starts Pilot’s work keeps its icon and never shows the mark, pointed at or tapped', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <button type="button" className="btn btn-sm btn-primary">
      <BusyIcon busy={false} starts>
        <Play className="icon" aria-hidden="true" />
      </BusyIcon>
      Resume
    </button>,
  );
  const resume = screen.getByRole('button', { name: 'Resume' });
  const { x, y } = boxOf(resume);
  expect(matchMedia('(hover: hover)').matches).toBe(false);

  for (const point of [() => resume.hover(), () => tap({ x: x + 4, y: y + 4 })]) {
    await point();
    expect(resume.element().matches(':hover')).toBe(true);
    await expect.element(resume.css('.lucide-play')).toBeVisible();
    await expect.element(resume.css('.job-glyph')).not.toBeVisible();
  }
});
