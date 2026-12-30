import { useEffect, useState } from 'react';
import { describe, expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { advance, setDate, stopClock } from './clock';

/** Says that it is late, once it has stood for 333 ms. */
function Late() {
  const [late, setLate] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLate(true), 333);
    return () => clearTimeout(timer);
  }, []);
  return <p>{late ? 'late' : 'in time'}</p>;
}

describe('A stopped clock', () => {
  test('stands until the test moves it, whatever waits meanwhile, and then draws what that changed', async () => {
    stopClock('2026-10-20T09:00:00Z');
    const screen = await render(<Late />);
    await advance(332);
    // An act that waits for the browser, and an assertion that looks again until it gives up.
    await screen.getByText('in time').hover();
    await expect(expect.element(screen.getByText('late'), { timeout: 300 }).toBeInTheDocument()).rejects.toThrow();
    expect(new Date().toISOString()).toBe('2026-10-20T09:00:00.332Z');
    expect(screen.getByText('late').query()).toBeNull();
    await advance(1);
    expect(screen.getByText('late').query()).not.toBeNull();
  });

  test('has its date set with no timer run', async () => {
    stopClock('2026-10-20T09:00:00Z');
    const screen = await render(<Late />);
    setDate('2026-10-20T12:00:00Z');
    expect(new Date().toISOString()).toBe('2026-10-20T12:00:00.000Z');
    expect(screen.getByText('late').query()).toBeNull();
  });

  test('has performance.now() go by it where the test asks, whatever the date is set to', async () => {
    stopClock(undefined, { performance: true });
    const began = performance.now();
    await expect(expect.poll(() => performance.now(), { timeout: 100 }).toBeGreaterThan(began)).rejects.toThrow();
    await advance(8_000);
    setDate('2026-10-20T09:00:00Z');
    expect(performance.now() - began).toBe(8_000);
  });

  test('runs again in the next test', async () => {
    expect(new Date().toISOString()).not.toMatch(/^2026-10-20T(?:09|12):00/);
    const began = performance.now();
    await expect.poll(() => performance.now()).toBeGreaterThan(began);
    await expect(advance(1)).rejects.toThrow('The clock runs: stopClock() stops it');
  });
});
