/** The fields that a person types words in, on this page and on an app's in its frame, which has types of its own. */

/** The input types for which a phone's keyboard comes up. */
const TYPED = new Set(['text', 'search', 'email', 'url', 'tel', 'password', 'number']);

/** Whether an element is such a field, by the types of the page that it is in: to this page's, one in a frame is none. */
function isTextField(element: Element | null): element is HTMLElement {
  const types = element?.ownerDocument.defaultView;
  if (!types) return false;
  if (element instanceof types.HTMLInputElement) return TYPED.has(element.type);
  return element instanceof types.HTMLTextAreaElement || (element instanceof types.HTMLElement && element.isContentEditable);
}

/** What stands in the field. */
const wordsIn = (field: HTMLElement): string => ('value' in field ? (field.value as string) : (field.textContent ?? ''));

/** Whether a reload would take words on the page: those of any field but one that has them again after it (`data-survives-reload`). */
export const hasWordsToLose = (page: Document): boolean =>
  [...page.querySelectorAll('textarea, input, [contenteditable]')].some(
    (field) => isTextField(field) && !field.hasAttribute('data-survives-reload') && wordsIn(field).trim() !== '',
  );

/**
 * Whether somebody types on the page, by what has the focus there. On an app's page a frame inside it that has it counts
 * as a text field: nothing here looks deeper, and no event tells of what goes on in it.
 */
export function isTypedOn(page: Document): boolean {
  const { activeElement, defaultView: types } = page;
  return isTextField(activeElement) || (page !== document && types !== null && activeElement instanceof types.HTMLIFrameElement);
}
