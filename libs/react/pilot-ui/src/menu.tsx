/**
 * A menu (the mockup's `.menu-pop`): it takes the focus on its first item as it opens, ↓
 * and ↑ moving it over its items, and gives it back as it closes, where the focus is lost then, to
 * what had it as it opened: Esc's close puts it back on the button the menu came from. One that
 * drops from its button (`Menu`) closes on a press outside it, on Esc, and when one of its items is
 * chosen; a switch in it turns with it open.
 */

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';
import { cn } from './cn';
import { LAYERS } from './escape';
import { focusLost } from './pop-sheet';
import { useDismiss } from './use-dismiss';

const CloseMenu = createContext<() => void>(() => undefined);

interface MenuProps {
  /** The menu's accessible name. */
  label: string;
  /** The class of the box that holds the button and the menu. */
  anchorClassName?: string;
  testId: string;
  trigger: (state: { open: boolean; toggle: () => void }) => ReactNode;
  children: ReactNode;
}

export function Menu({ label, anchorClassName, testId, trigger, children }: MenuProps) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const anchor = useDismiss(LAYERS.menu, open, close);

  return (
    <div className={cn('menu-anchor', anchorClassName)} ref={anchor}>
      {trigger({ open, toggle: () => setOpen(!open) })}
      {open && (
        <MenuPop label={label} onClose={close} testId={testId}>
          {children}
        </MenuPop>
      )}
    </div>
  );
}

interface MenuPopProps {
  /** The menu's accessible name. */
  label: string;
  className?: string;
  /** A chosen item's close. */
  onClose: () => void;
  /** Where the focus goes as it closes where what had it as it opened is gone. */
  fallback?: () => HTMLElement | null;
  testId: string;
  children: ReactNode;
}

/** The menu's items, those shown and enabled, in their order. */
const itemsOf = (menu: HTMLElement) =>
  [...menu.querySelectorAll<HTMLElement>('[role="menuitem"], [role="menuitemcheckbox"], [role="menuitemradio"]')].filter(
    (item) => !item.matches(':disabled') && item.getClientRects().length > 0,
  );

/** The menu itself, for a user that places it: it takes the focus and keeps the keys. */
export function MenuPop({ label, className, onClose, fallback, testId, children }: MenuPopProps) {
  const menu = useRef<HTMLDivElement>(null);
  const [had] = useState(() => document.activeElement);
  const otherwise = useRef(fallback);
  useLayoutEffect(() => {
    otherwise.current = fallback;
  });
  useLayoutEffect(() => {
    itemsOf(menu.current!)[0]?.focus({ preventScroll: true });
  }, []);
  useEffect(
    () => () => {
      if (!focusLost()) return;
      const back = had instanceof HTMLElement && had.isConnected ? had : otherwise.current?.();
      if (back?.isConnected) back.focus({ preventScroll: true });
    },
    [had],
  );

  // ↓ and ↑ from an item or the menu itself, round its ends; a field in it keeps its own.
  const moveOver = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const items = itemsOf(event.currentTarget);
    const at = items.indexOf(event.target as HTMLElement);
    if (items.length === 0 || (at === -1 && event.target !== event.currentTarget)) return;
    event.preventDefault();
    const step = event.key === 'ArrowDown' ? 1 : -1;
    const next = at === -1 ? (step > 0 ? 0 : items.length - 1) : (at + step + items.length) % items.length;
    items[next].focus({ preventScroll: true });
  };

  return (
    <div ref={menu} className={cn('menu-pop', className)} role="menu" aria-label={label} tabIndex={-1} onKeyDown={moveOver} data-testid={testId}>
      <CloseMenu.Provider value={onClose}>{children}</CloseMenu.Provider>
    </div>
  );
}

interface MenuItemProps {
  icon: LucideIcon;
  onSelect: () => void;
  testId: string;
  children: ReactNode;
}

export function MenuItem({ icon: Icon, onSelect, testId, children }: MenuItemProps) {
  const close = useContext(CloseMenu);
  return (
    <button
      type="button"
      role="menuitem"
      className="menu-item"
      onClick={() => {
        close();
        onSelect();
      }}
      data-testid={testId}
    >
      <Icon className="icon" aria-hidden="true" />
      {children}
    </button>
  );
}

interface MenuSwitchProps {
  icon: ReactNode;
  on: boolean;
  /** A press is on its way: another does nothing. */
  pending: boolean;
  title: string;
  /** The row's press, which leaves the menu open unless it calls `close`. */
  onPress: (close: () => void) => void;
  testId: string;
  children: ReactNode;
}

/** A row that turns something on or off, its switch at the row's end. */
export function MenuSwitch({ icon, on, pending, title, onPress, testId, children }: MenuSwitchProps) {
  const close = useContext(CloseMenu);
  return (
    <button
      type="button"
      role="menuitemcheckbox"
      className="menu-item menu-switch"
      aria-checked={on}
      aria-disabled={pending || undefined}
      title={title}
      onClick={() => onPress(close)}
      data-testid={testId}
    >
      {icon}
      <span className="menu-switch-name">{children}</span>
      <span className="track">
        <span className="knob" />
      </span>
    </button>
  );
}
