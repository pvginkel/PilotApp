/** A figure's words on the dashboard, by its format (F160.11). */

import { expect, test } from 'vitest';
import { figure, multiple, percent, whole } from '@/lib/dashboard/figures';

test('a figure reads in its format', () => {
  expect(figure('usd', 2.285275)).toBe('$2.29');
  expect(figure('usd', 1234.5)).toBe('$1,234.50');
  expect(figure('count', 16)).toBe('16');
  expect(figure('count', 3.2)).toBe('3.2');
  expect(figure('count', 3.25)).toBe('3.25');
  expect(figure('count', 12345)).toBe('12,345');
  expect(figure('tokens', 950)).toBe('950');
  expect(figure('tokens', 1500)).toBe('1.5k');
  expect(figure('tokens', 45_000)).toBe('45k');
  expect(figure('tokens', 2_400_000)).toBe('2.4M');
  expect(figure('seconds', 42)).toBe('42s');
  expect(figure('seconds', 125)).toBe('2m 05s');
  expect(figure('seconds', 4_040)).toBe('1h 07m');
  expect(figure('share', 0.4)).toBe('40%');
  expect(figure('share', 0.045)).toBe('4.5%');
  expect(figure('usd', null)).toBe('–');
  expect(whole(2513)).toBe('2,513');
  expect(percent(0.5157)).toBe('52%');
  expect(multiple(1.0315)).toBe('1.0×');
  expect(multiple(0.9685)).toBe('0.97×');
  expect(multiple(12.4)).toBe('12×');
});
