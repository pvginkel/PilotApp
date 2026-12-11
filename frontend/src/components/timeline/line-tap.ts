import type { MouseEvent } from 'react';

/** Whether a tap on a line fell on a control of its own, which acts alone (F13.9). */
export const onControl = (event: MouseEvent) => (event.target as Element).closest('a, button, [role="menu"]') !== null;
