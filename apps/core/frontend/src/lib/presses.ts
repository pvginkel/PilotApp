/**
 * One press that writes at a time in all of Pilot's page (F148): this page and each app's in its frame have a lock of
 * their own (pilot-ui's use-press.ts), and each says here whether a press is under way in it, and hears whether one is
 * in any other. What it says of itself it doesn't hear, so that its next press waits for nobody.
 *
 * A write that no press made, which an app says too, keeps no press waiting. A reload that would take the page waits for
 * either.
 */

import { told, type Told } from 'pilot-core-frame';
import { sharePresses } from 'pilot-ui';

interface Presses {
  /** Whether one is under way in another page. */
  elsewhere: Told<boolean>;
  /** Says whether one is in this page. */
  tell: (underWay: boolean) => void;
  /** Says whether a write is under way in this page, by no press too. */
  tellWrite: (underWay: boolean) => void;
  /** Whether it is saving something, by the one word or the other. */
  isSaving: () => boolean;
  /** The page goes, and its press with it. */
  leave: () => void;
}

interface PressingPage {
  /** A press that writes. */
  underWay: boolean;
  /** A write, by a press or by none. */
  writing: boolean;
  hear: (elsewhere: boolean) => void;
}

const pages = new Set<PressingPage>();

const isSaving = ({ underWay, writing }: PressingPage) => underWay || writing;

/** Whether any of the pages is saving something, this one or an app's. */
export const isAnySaving = (): boolean => [...pages].some(isSaving);

const tellAll = () => pages.forEach((page) => page.hear([...pages].some((other) => other !== page && other.underWay)));

/** The presses of one more page. */
export function joinPresses(): Presses {
  const { tell: hear, ...elsewhere } = told(false);
  const page: PressingPage = { underWay: false, writing: false, hear };
  pages.add(page);
  tellAll();
  return {
    elsewhere,
    tell: (underWay) => {
      page.underWay = underWay;
      tellAll();
    },
    tellWrite: (underWay) => void (page.writing = underWay),
    isSaving: () => isSaving(page),
    leave: () => {
      pages.delete(page);
      tellAll();
    },
  };
}

/** This page's presses are one of all the pages' from here on; runs once, before the first render. */
export function startPresses(): void {
  const { elsewhere, tell } = joinPresses();
  sharePresses({ elsewhere: elsewhere.read, tell });
}
