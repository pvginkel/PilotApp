import type { MouseEvent } from 'react';

/** Whether a tap on a line fell on a control of its own, or on its Close's question, which act alone (F13.9). */
export const onControl = (event: MouseEvent) => (event.target as Element).closest('a, button, [role="menu"], .line-confirm') !== null;
