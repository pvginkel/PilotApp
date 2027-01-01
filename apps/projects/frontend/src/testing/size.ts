/** The UI's size as the person picked it, which the app has of the shell (main.tsx), and a test of itself. */

import { told } from 'pilot-core-frame';

const { tell, ...picked } = told<number | null>(null);

export const SIZE = picked;

/** The page at a step picked, from 0, 97 %, to 4, 110 %; at null nobody has picked one. */
export const pickSize = tell;
