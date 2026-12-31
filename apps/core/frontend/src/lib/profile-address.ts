/** The profile page's address (routes/profile.tsx), a screen of the page's own, as no app has it. */

export const PROFILE = '/profile';

/** Whether an address is that page's, by its path alone. */
export const isProfile = (href: string): boolean => href.split(/[?#]/, 1)[0] === PROFILE;
