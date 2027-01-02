/**
 * The frame on a phone (F98.3): no bar of the app's over the screen, whose own head is the page's top, the arrow to
 * the home its first part, a project's. What stands over and under it on the home and on Chat's list is the shell's,
 * and where the arrow goes tests/projects/phone-home.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { HomeArrow } from '@/components/shell/home-button';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import { boxOf } from 'pilot-ui/testing/boxes';
import { SaysInView } from '@/testing/in-view';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { projectHead } from '@/testing/project';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;

const nothing = () => undefined;

test('The frame on a phone has a project’s head for the page’s top, the arrow to the home its first part', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <WindowFrame>
      <div className="screen-stack">
        <PhoneBody away={false} inView>
          <InProject>
            <div className="project-main">
              <PhoneHeadFrame
                project={projectHead({ status: 'paused' })}
                home={<HomeArrow tinted={false} onHome={nothing} />}
                warning={null}
                menu={<button type="button" aria-label="The project’s menu" />}
                onPlan={nothing}
              />
            </div>
          </InProject>
        </PhoneBody>
      </div>
    </WindowFrame>,
  );
  const head = screen.getByTestId('project.head');
  const home = screen.getByTestId('shell.home-button');
  expect(boxOf(head)).toMatchObject({ x: 0, y: 0, width: PHONE.width });
  await expect.element(home).toBeVisible();
  await expect.element(home).toHaveAccessibleName('All projects');
  expect(head.element().querySelector('button, a[href], input, select, [tabindex]')).toBe(home.element());
  const arrow = boxOf(home);
  expect(arrow.right).toBeLessThanOrEqual(boxOf(screen.getByTestId('project.name')).x);
  expect(arrow.width).toBeCloseTo(36 * ZOOM, 1);
});

test('What lies in it on a phone is out of view while the shell hides the page’s frame, laid out there as it was', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const body = (inView: boolean) => (
    <PhoneBody away={false} inView={inView}>
      <SaysInView />
    </PhoneBody>
  );
  const screen = await mount(body(true));
  const says = screen.getByTestId('in-view');
  await expect.element(says).toHaveTextContent('in view');
  await screen.rerender(body(false));
  await expect.element(says).toHaveTextContent('out of view');
  await expect.element(says).toBeVisible();
  await expect.element(screen.getByTestId('shell.centre')).not.toHaveAttribute('inert');
});
