/**
 * The composer's field (F44.1; the permalinks mockup's composer): plain text and Markdown, holding
 * the words and, inline, a chip per thing of Pilot's it names (F39.3). A chip is the thing's icon
 * and its name cut at 40 characters (F186.3), and its cross, *Leave it out*, drops it. Its text is
 * its words, a line break a newline and a chip the thing's full link, standing apart from the
 * words by white space, so that the message Send writes carries the link (F38.3); a text put in it
 * from outside — the words kept in the browser, a chip Discuss puts at its start — is drawn with
 * each link of this stage's as a chip. A paste brings plain text, each link of this stage's in it a
 * chip at the caret; a drop brings plain text, and no key makes bold: it is no rich text editor. A
 * copy or a cut of what is selected in it gives its text, a chip its link. A link that turns out to
 * name nothing, or what is gone, is its words again. One line at rest, growing to five, then
 * scrolling, its window whole lines; Enter breaks the line and Ctrl+Enter (Cmd+Enter) sends
 * (F110), or the other way round where the person has it so (D508). While it has the focus, its
 * parent, the composer's box that holds Send, is kept in view.
 * A chip draws from what its link reads as (`ThingChip`), which the composer reads (read-chip.tsx).
 */

import {
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type ComponentType,
  type KeyboardEvent,
  type Ref,
  type RefObject,
} from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import { cssPx } from 'pilot-ui';
import { ThingIcon } from '@/components/shared/thing-icon';
import type { Permalink } from '@/hooks/use-permalink';
import { CHIP_NAME, cutName, ownLinksIn } from '@/lib/permalinks';

const CHIP = 'chip-ref';

/** The `keyCode` of a key that an input method takes. */
const INPUT_METHOD = 229;

/** What may follow a link in text and leave it whole: white space, or the stop of a sentence and white space. */
const ENDS_LINK = /^[.,;:!?)]*(?:\s|$)/;

/** A piece of the field's text: words, or a chip's link. */
type Piece = string | { link: string };

function piecesOf(node: Node): Piece[] {
  const pieces: Piece[] = [];
  const walk = (parent: Node) => {
    for (const child of parent.childNodes) {
      if (child instanceof Text) pieces.push(child.data.replace(/\u00a0/g, ' '));
      else if (child instanceof HTMLElement && child.classList.contains(CHIP)) pieces.push({ link: child.dataset.link! });
      else if (child.nodeName === 'BR') pieces.push('\n');
      else {
        // A line the browser made a block of its own.
        if (/^(DIV|P)$/.test(child.nodeName) && !endsLine(pieces)) pieces.push('\n');
        walk(child);
      }
    }
  };
  walk(node);
  return pieces;
}

function endsLine(pieces: readonly Piece[]): boolean {
  const last = pieces.at(-1);
  return last === undefined || (typeof last === 'string' && last.endsWith('\n'));
}

/** The pieces as text, each link set apart from the words by white space. */
export function textOf(pieces: readonly Piece[]): string {
  let text = '';
  pieces.forEach((piece, index) => {
    if (typeof piece === 'string') {
      text += piece;
      return;
    }
    if (text !== '' && !/[\s(]$/.test(text)) text += ' ';
    text += piece.link;
    const after = pieces.slice(index + 1).map((each) => (typeof each === 'string' ? each : ' ')).join('');
    if (!ENDS_LINK.test(after)) text += ' ';
  });
  // A line break at the field's end shows no line of its own: the browser writes a second.
  return text.endsWith('\n') ? text.slice(0, -1) : text;
}

/** The field's text, as Send writes it. */
const fieldText = (node: Node) => textOf(piecesOf(node));

function chipFor(link: string): HTMLElement {
  const chip = document.createElement('span');
  chip.className = CHIP;
  chip.contentEditable = 'false';
  chip.dataset.link = link;
  chip.dataset.testid = 'chat.composer.chip';
  return chip;
}

/** `text` as the field holds it: its words, each link of this stage's a chip. */
function nodesOf(text: string): Node[] {
  const nodes = ownLinksIn(text).map((piece) => (piece.own ? chipFor(piece.text) : document.createTextNode(piece.text)));
  if (text.endsWith('\n')) nodes.push(document.createTextNode('\n'));
  return nodes;
}

const chipsIn = (field: HTMLElement) => [...field.querySelectorAll<HTMLElement>(`.${CHIP}`)];

/** Puts the focus in the field, the caret at its end. */
export function focusAtEnd(field: HTMLElement): void {
  field.focus();
  const range = document.createRange();
  range.selectNodeContents(field);
  range.collapse(false);
  const selection = getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
}

/** Puts the focus in the field, the caret where it stands in it, else at its end, as the textarea it replaced kept its own. */
export function focusField(field: HTMLElement): void {
  const selection = getSelection();
  if (selection !== null && selection.rangeCount > 0 && field.contains(selection.getRangeAt(0).commonAncestorContainer)) field.focus();
  else focusAtEnd(field);
}

/** Each chip's key, for its portal. */
const keys = new WeakMap<HTMLElement, number>();
let lastKey = 0;
const keyOf = (chip: HTMLElement) => {
  if (!keys.has(chip)) keys.set(chip, ++lastKey);
  return keys.get(chip)!;
};

/**
 * Breaks the line at the caret as the browser does for Enter by itself, its undo included, and keeps the caret in sight,
 * which the browser does for a key of its own alone.
 */
function breakLine(field: HTMLElement): void {
  document.execCommand('insertLineBreak');
  // On an empty line the caret has no box, while what stands behind it has one on every line.
  const rest = getSelection()!.getRangeAt(0).cloneRange();
  rest.setEnd(field, field.childNodes.length);
  const [caret] = rest.getClientRects();
  const from = field.getBoundingClientRect().top;
  const [top, bottom] = [caret.top, caret.bottom].map((edge) => cssPx(edge - from) - field.clientTop);
  if (top < 0) field.scrollTop += top;
  else if (bottom > field.clientHeight) field.scrollTop += bottom - field.clientHeight;
}

/**
 * What a key does that the browser doesn't do by itself: an Enter that sends, or one with Ctrl that breaks the line, for which
 * the browser does nothing. Null for any other, which is the browser's.
 */
function enterDoes(event: KeyboardEvent, enterSends: boolean): 'send' | 'break' | null {
  // An Enter that ends an input method's word is that word's alone. Safari's comes once the word has ended, when only its
  // code still says so.
  if (event.key !== 'Enter' || event.nativeEvent.isComposing || event.keyCode === INPUT_METHOD) return null;
  const withCtrl = event.ctrlKey || event.metaKey;
  const alone = !withCtrl && !event.shiftKey && !event.altKey;
  if (enterSends ? alone : withCtrl) return 'send';
  return withCtrl ? 'break' : null;
}

/** Puts `text` in place of what is selected, each link of this stage's in it a chip, the caret behind it. */
function insertText(selection: Selection, text: string): void {
  const nodes = nodesOf(text);
  const range = selection.getRangeAt(0);
  range.deleteContents();
  const last = nodes.at(-1);
  nodes.reverse().forEach((node) => range.insertNode(node));
  if (last !== undefined) range.setEndAfter(last);
  range.collapse(false);
  selection.removeAllRanges();
  selection.addRange(range);
}

/** Copies the text of what is selected, a chip its link; where nothing is, the event is left to the browser. */
function copySelected(event: ClipboardEvent): void {
  const selection = getSelection()!;
  if (selection.rangeCount === 0 || selection.isCollapsed) return;
  event.preventDefault();
  event.clipboardData.setData('text/plain', fieldText(selection.getRangeAt(0).cloneContents()));
}

/** Takes a chip out, with the space after it, which Discuss put there. */
function takeOut(chip: HTMLElement): void {
  const after = chip.nextSibling;
  if (after instanceof Text && after.data.startsWith(' ')) after.deleteData(0, 1);
  chip.remove();
}

/** Puts a chip's link in its place as words, the caret kept where it stood in the field. */
function asWords(chip: HTMLElement, field: HTMLElement): void {
  const selection = getSelection()!;
  const caret = selection.rangeCount === 0 ? null : selection.getRangeAt(0).cloneRange();
  chip.replaceWith(chip.dataset.link!);
  if (caret !== null && document.activeElement === field) {
    selection.removeAllRanges();
    selection.addRange(caret);
  }
}

/**
 * The field's text, drawn anew where `value` isn't what the field holds, the field kept in view while it has the focus. Answers
 * its chips, and `edited`, which is called after each edit of the field.
 */
function useFieldText(field: RefObject<HTMLDivElement | null>, value: string, onChange: (value: string) => void) {
  const [chips, setChips] = useState<readonly HTMLElement[]>([]);
  /** The text the field holds as last drawn or edited: a value other than it comes from outside. */
  const held = useRef<string | null>(null);

  useLayoutEffect(() => {
    const element = field.current!;
    if (held.current !== value) {
      held.current = value;
      element.replaceChildren(...nodesOf(value));
      setChips(chipsIn(element));
      if (document.activeElement === element) focusAtEnd(element);
    }
    if (document.activeElement === element) element.parentElement!.scrollIntoView({ block: 'nearest' });
  }, [field, value]);

  /** The field as edited: its text told, its chips drawn. */
  const edited = () => {
    const element = field.current!;
    const text = fieldText(element);
    held.current = text;
    setChips(chipsIn(element));
    onChange(text);
  };

  return { chips, edited };
}

interface ChatFieldProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  /** Enter sends and Ctrl+Enter breaks the line; else the other way round. */
  enterSends: boolean;
  label: string;
  placeholder: string;
  /** It takes no message. */
  disabled?: boolean;
  /** It takes no typing for now and keeps the focus: the chat's message on its way. */
  readOnly?: boolean;
  /** Draws what stands in a chip, from what its link reads as (`ThingChip`). */
  chip: ComponentType<ChipProps>;
  testId: string;
  ref?: Ref<HTMLDivElement>;
}

export function ChatField({ value, onChange, onSend, enterSends, label, placeholder, disabled = false, readOnly = false, chip: Chip, testId, ref }: ChatFieldProps) {
  const field = useRef<HTMLDivElement>(null);
  useImperativeHandle(ref, () => field.current!, []);
  const { chips, edited } = useFieldText(field, value, onChange);
  const blocked = disabled || readOnly;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const does = enterDoes(event, enterSends);
    if (does === null) return;
    event.preventDefault();
    if (does === 'send') onSend();
    else if (!blocked) breakLine(event.currentTarget);
  };

  const onPaste = (event: ClipboardEvent<HTMLDivElement>) => {
    event.preventDefault();
    const selection = getSelection()!;
    if (blocked || selection.rangeCount === 0) return;
    insertText(selection, event.clipboardData.getData('text/plain').replace(/\r\n?/g, '\n'));
    edited();
  };

  const onCut = (event: ClipboardEvent<HTMLDivElement>) => {
    copySelected(event);
    if (blocked || !event.defaultPrevented) return;
    getSelection()!.deleteFromDocument();
    edited();
  };

  const leaveOut = (chip: HTMLElement) => {
    takeOut(chip);
    edited();
    focusAtEnd(field.current!);
  };

  /** A chip whose link names nothing, or what is gone. */
  const unchip = (chip: HTMLElement) => {
    if (!chip.isConnected) return;
    asWords(chip, field.current!);
    edited();
  };

  return (
    <>
      <div
        ref={field}
        className="field chat-field"
        contentEditable={blocked ? false : 'plaintext-only'}
        // While it waits it takes no input of any kind, and keeps the focus.
        tabIndex={readOnly ? 0 : undefined}
        role="textbox"
        aria-multiline="true"
        aria-label={label}
        aria-placeholder={placeholder}
        aria-disabled={disabled || undefined}
        aria-readonly={readOnly || undefined}
        data-empty={value === '' || undefined}
        data-survives-reload
        data-testid={testId}
        onInput={edited}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        onCopy={copySelected}
        onCut={onCut}
      />
      {chips.map((chip) =>
        createPortal(
          <Chip link={chip.dataset.link!} onLeaveOut={() => leaveOut(chip)} onUnnamed={() => unchip(chip)} disabled={blocked} />,
          chip,
          keyOf(chip),
        ),
      )}
    </>
  );
}

export interface ChipProps {
  link: string;
  onLeaveOut: () => void;
  /** Its link names nothing, or what is gone. */
  onUnnamed: () => void;
  disabled: boolean;
}

/** A chip's icon, name and cross, on what its link reads as; while that is under way, its link stands for the name. */
export function ThingChip({ link, read, onLeaveOut, onUnnamed, disabled }: ChipProps & { read: Permalink | undefined }) {
  const named = read?.thing && !read.thing.gone ? read.thing : null;
  const unnamed = read !== undefined && named === null;
  useEffect(() => {
    if (unnamed) onUnnamed();
  });
  return (
    <>
      {named !== null && <ThingIcon thing={named} className="icon" />}
      <span className="label" title={named?.name ?? link} data-testid="chat.composer.chip.label">
        {named === null ? cutName(link, CHIP_NAME) : cutName(named.name, CHIP_NAME)}
      </span>
      <button
        type="button"
        className="chip-x"
        tabIndex={-1}
        disabled={disabled}
        onMouseDown={(event) => event.preventDefault()}
        onClick={onLeaveOut}
        title="Leave it out"
        aria-label="Leave it out"
        data-testid="chat.composer.chip.remove"
      >
        <X className="icon" aria-hidden="true" />
      </button>
    </>
  );
}
