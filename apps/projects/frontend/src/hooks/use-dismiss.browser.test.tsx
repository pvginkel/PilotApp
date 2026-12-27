/** How a menu and a popover close on a press outside them (use-dismiss.ts), which does nothing else, on the page's own pieces that hold the hook. */

import { Link, useLocation } from '@tanstack/react-router';
import { expect, onTestFinished, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Menu } from '@/components/shared/menu';
import { Popover } from '@/components/shared/popover';
import { mount } from '@/testing/mount';

/** A head's popover beside its menu, a link to another project, and the address the page is at. */
function Head() {
  return (
    <>
      <Popover
        label="The plan"
        className="plan-pop"
        testId="plan"
        trigger={({ toggle }) => (
          <button type="button" className="btn" onClick={toggle}>
            Step
          </button>
        )}
      >
        Pack the car
      </Popover>
      <Menu
        label="The project’s menu"
        testId="menu"
        trigger={({ open, toggle }) => (
          <button type="button" className="btn" aria-expanded={open} onClick={toggle}>
            More
          </button>
        )}
      >
        <button type="button" role="menuitem" className="menu-item">
          Finish
        </button>
      </Menu>
      <Link to="/projects/$address" params={{ address: 'biking' }} style={{ position: 'fixed', left: 600, top: 300 }}>
        Biking
      </Link>
      <output data-testid="address">{useLocation().href}</output>
    </>
  );
}

test('a press outside it that closes it does nothing else, on a button or a link, a menu’s the same; a press that ends in no click leaves the next one its own', async () => {
  let clicks = 0;
  const heard = () => (clicks += 1);
  document.addEventListener('click', heard);
  onTestFinished(() => document.removeEventListener('click', heard));
  const screen = await mount(<Head />, { at: '/projects/camping' });
  const button = (name: string) => screen.getByRole('button', { name });
  const [plan, menu, link, address] = [screen.getByTestId('plan'), screen.getByTestId('menu'), screen.getByRole('link', { name: 'Biking' }), screen.getByTestId('address')];

  // The popover's closing press, on the menu's button: the menu stays shut until the next.
  await button('Step').click();
  await expect.element(plan).toBeVisible();
  expect(clicks).toBe(1);
  await button('More').click();
  await expect.element(plan).not.toBeInTheDocument();
  expect(clicks).toBe(1);
  await expect.element(button('More')).toHaveAttribute('aria-expanded', 'false');
  await button('More').click();
  await expect.element(menu).toBeVisible();
  expect(clicks).toBe(2);

  // The menu's closing press, on a link: the address stays until the next.
  await link.click();
  await expect.element(menu).not.toBeInTheDocument();
  expect(clicks).toBe(2);
  await expect.element(address).toHaveTextContent('/projects/camping');
  await link.click();
  await expect.element(address).toHaveTextContent('/projects/biking');

  // The right button's press closes the popover and has no click: the next press is heard, a key's
  // on a focused button too, which comes with no press before its click.
  await button('Step').click();
  await expect.element(plan).toBeVisible();
  await address.click({ button: 'right' });
  await expect.element(plan).not.toBeInTheDocument();
  (button('More').element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await expect.element(menu).toBeVisible();
});
