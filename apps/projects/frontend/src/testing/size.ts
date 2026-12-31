/** The UI's size as the person picked it (lib/look.ts). */

import { SIZE } from '@/lib/look';

/** The page at a step picked, from 0, 97 %, to 4, 110 %. */
export const pickSize = (step: number): void => SIZE.keep(step);
