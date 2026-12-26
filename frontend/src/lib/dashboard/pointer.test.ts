/**
 * Where the pointer's panel stands (F164.3): at the pointer's right and under it, at its left where the
 * right has no room, inside the window, and never over the pointer.
 */

import { describe, expect, test } from 'vitest';
import { tipSpot } from '@/lib/dashboard/pointer';

describe('The panel stands', () => {
  const window = { width: 1000, height: 600 };
  const size = { width: 300, height: 100 };

  test('at the pointer’s right and under it, and at its left where the right has no room', () => {
    expect(tipSpot({ x: 200, y: 100 }, size, window)).toEqual({ x: 214, y: 114 });
    // To 8 px from the window's edge.
    expect(tipSpot({ x: 678, y: 100 }, size, window)).toEqual({ x: 692, y: 114 });
    expect(tipSpot({ x: 679, y: 100 }, size, window)).toEqual({ x: 365, y: 114 });
  });

  test('no lower than the window’s foot, beside the pointer; and with room at neither side over it there', () => {
    expect(tipSpot({ x: 200, y: 590 }, size, window)).toEqual({ x: 214, y: 492 });
    const phone = { width: 340, height: 600 };
    expect(tipSpot({ x: 170, y: 100 }, size, phone)).toEqual({ x: 8, y: 114 });
    expect(tipSpot({ x: 170, y: 590 }, size, phone)).toEqual({ x: 8, y: 476 });
  });
});
