/**
 * The gold bar (F125, F135.7): what holds work in Pilot, by the conditions that the apps have Core keep, each in finished
 * words (conditions.ts). Off a phone a badge each in the top bar, after the navigation, its whole line its title; one
 * that has a button is a button itself, which opens a popover with its line and that, so that a stray click on the bar
 * does nothing. Where the bar is too short for the navigation and every badge, each is its icon alone, its words kept for
 * a screen reader. On a phone a line each across the page's top, over whatever screen shows: its icon and its words on
 * one line, without the time, cut where they do not fit, which opens a flyout with the whole line and its button. Each
 * stands while its condition does, and nothing dismisses it. A time has its date once it is of an earlier day than the
 * reader's today.
 */

import { useLayoutEffect, useRef, type RefObject } from 'react';
import { ChevronDown, Hourglass, OctagonPause, Play, RefreshCw, ServerOff, type LucideIcon } from 'lucide-react';
import { clockFormat, cssPx, hasSize, Popover, SizeObserver, StartsWork, Time, usePress, useToday } from 'pilot-ui';
import type { PressCondition } from '@/hooks/use-condition-press';
import { detailOf, sinceOf, type Condition } from '@/lib/conditions';

const ICONS: Record<Condition['icon'], LucideIcon> = {
  'server-off': ServerOff,
  'refresh-cw': RefreshCw,
  'octagon-pause': OctagonPause,
  hourglass: Hourglass,
};

/** A condition's picture, by the name that Core has for it. A page that is open as a newer Core comes can get one that it hasn't. */
function ConditionIcon({ icon }: Pick<Condition, 'icon'>) {
  const Icon = ICONS[icon] ?? ServerOff;
  return <Icon className="icon" aria-hidden="true" />;
}

interface GoldProps {
  /** In the order in which they stand. */
  conditions: Condition[];
  /** Presses the button of one, by its address. */
  onPress: PressCondition;
}

/** The top bar's badges; a phone has the lines instead. */
export function GoldBadges({ conditions, onPress }: GoldProps) {
  const today = useToday();
  const badges = useRef<HTMLDivElement>(null);
  useBadgesFirst(badges);
  return (
    // A live region from the first render on, so that a badge coming in is announced.
    <div ref={badges} className="gold-badges" role="status" aria-label="What holds all work" data-testid="shell.gold-badges">
      {conditions.map((condition) => (
        <GoldBadge key={condition.id} condition={condition} today={today} onPress={onPress} />
      ))}
    </div>
  );
}

/**
 * Stands the badges as their icons alone while the last part of the bar that they are in, with their words, runs past
 * its end: measured with the words whenever the bar's width or its parts change.
 */
function useBadgesFirst(ref: RefObject<HTMLDivElement | null>): void {
  useLayoutEffect(() => {
    const badges = ref.current!;
    const bar = badges.parentElement!;
    // React writes `className` only when it changes, so the class set here stays.
    const fit = () => {
      if (!hasSize(bar)) return;
      badges.classList.remove('icons');
      const end = cssPx(bar.getBoundingClientRect().right) - parseFloat(getComputedStyle(bar).paddingRight);
      badges.classList.toggle('icons', cssPx(bar.lastElementChild!.getBoundingClientRect().right) > end + 0.5);
    };
    // The bar's height stays as the badges change form, so an observer of it hears its width alone.
    const resized = new SizeObserver(fit);
    resized.observe(bar);
    const changed = new MutationObserver(fit);
    changed.observe(bar, { childList: true, subtree: true, characterData: true });
    return () => {
      resized.disconnect();
      changed.disconnect();
    };
  }, [ref]);
}

interface GoldOneProps {
  condition: Condition;
  today: string;
  onPress: PressCondition;
}

function GoldBadge({ condition, today, onPress }: GoldOneProps) {
  const since = sinceOf(condition, today);
  const words = (
    <>
      <ConditionIcon icon={condition.icon} />
      <span className="words" data-testid="shell.gold-badges.badge.words">
        {condition.words} since {since}
      </span>
    </>
  );
  if (condition.button === null) {
    return (
      <span
        className="gold-badge"
        title={`${condition.title} since ${since}. ${detailOf(condition, today)}`}
        data-condition={condition.key}
        data-testid="shell.gold-badges.badge"
      >
        {words}
      </span>
    );
  }
  return (
    <Popover
      label={condition.words}
      anchorClassName="gold-badge-wrap"
      className="gold-pop"
      testId="shell.gold-badges.popover"
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="gold-badge"
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={toggle}
          data-condition={condition.key}
          data-testid="shell.gold-badges.badge"
        >
          {words}
          <ChevronDown className="icon chev" aria-hidden="true" />
        </button>
      )}
    >
      {(close) => <GoldLine condition={condition} today={today} onPress={onPress} onPressed={close} testId="shell.gold-badges.popover.line" />}
    </Popover>
  );
}

/** A phone's lines, across the page's top. */
export function GoldBar({ conditions, onPress }: GoldProps) {
  const today = useToday();
  return (
    // A live region from the first render on, so that a line coming in is announced.
    <div className="gold-bar" role="status" aria-label="What holds all work" data-testid="shell.gold-bar">
      {conditions.map((condition) => (
        <GoldStrip key={condition.id} condition={condition} today={today} onPress={onPress} />
      ))}
    </div>
  );
}

/** A condition's one line on a phone, and the flyout that it opens. */
function GoldStrip({ condition, today, onPress }: GoldOneProps) {
  return (
    <Popover
      label={condition.words}
      className="gold-pop"
      testId="shell.gold-bar.popover"
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="gold-strip"
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={toggle}
          data-condition={condition.key}
          data-testid="shell.gold-bar.line"
        >
          <ConditionIcon icon={condition.icon} />
          <span className="words" data-testid="shell.gold-bar.line.words">
            {condition.words}
          </span>
          <ChevronDown className="icon chev" aria-hidden="true" />
        </button>
      )}
    >
      {(close) => <GoldLine condition={condition} today={today} onPress={onPress} onPressed={close} testId="shell.gold-bar.popover.line" />}
    </Popover>
  );
}

interface GoldLineProps extends GoldOneProps {
  /** Called as the press on its button is taken. */
  onPressed: () => void;
  testId: string;
}

/** A condition's whole line, with its button: in a badge's popover, and in a phone's flyout. */
function GoldLine({ condition, today, onPress, onPressed, testId }: GoldLineProps) {
  return (
    <div className="gold-line" data-condition={condition.key} data-testid={testId}>
      <ConditionIcon icon={condition.icon} />
      <div className="gold-body">
        <p data-testid="shell.gold-line.text">
          <strong>
            {condition.title} since <Time at={condition.since} format={clockFormat(condition.since, today)} />.
          </strong>{' '}
          {detailOf(condition, today)}
        </p>
        {condition.button !== null && (
          <div className="gold-actions">
            <GoldButton button={condition.button} onPress={onPress} onPressed={onPressed} />
          </div>
        )}
      </div>
    </div>
  );
}

interface GoldButtonProps extends Pick<GoldLineProps, 'onPress' | 'onPressed'> {
  button: NonNullable<Condition['button']>;
}

/** The one thing that can be done about a condition. No condition says what its button's icon is, so each has the one that lets held work go. */
function GoldButton({ button: { words, does, address }, onPress, onPressed }: GoldButtonProps) {
  const press = usePress();
  const start = () => {
    // One press that writes at a time (F148); the popover closes on it, so it shows no spinner.
    if (press.run(() => onPress(address)) !== null) onPressed();
  };
  return (
    <button type="button" className="gold-btn" title={does} disabled={press.held !== null} onClick={start} data-testid="shell.gold-line.button">
      <StartsWork>
        <Play className="icon" aria-hidden="true" />
      </StartsWork>
      {words}
    </button>
  );
}
