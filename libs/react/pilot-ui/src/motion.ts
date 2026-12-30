/**
 * A smooth scroll's behaviour: instant under the reduced-motion setting (D175), which no style rule
 * reaches for a scroll a script asks to be smooth.
 */

export const smoothly = (): ScrollBehavior => (window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth');
