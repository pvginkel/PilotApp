/**
 * The usage ring (F196): the week's share of the subscription's quota, for the blue bar of a page, right
 * before the avatar. White on it, amber from 75% and red from 90%, its filled part outlined, with a notch
 * where the work will next stop; no figure on it, its share its accessible name, and empty while there is
 * no share to show. A readout, never an alert: the halt is the gold bar's. A press opens its popover: the
 * plan's limits, a line each with its name, its reset and its share over its bar, then the week by product
 * (F196.4), the age of the figures over them while the reading is stale, and at its foot what may be
 * pre-approved for the week's next halt (usage-ahead.tsx). An open one follows the usage as it moves.
 */

import { clsx } from 'clsx';
import { Popover, resetFormat, Time, useToday } from 'pilot-ui';
import type { AgentsClient, Press } from './page';
import type { Usage } from './usage';
import { UsageAhead } from './usage-ahead';
import { useUsage } from './use-usage';
import { useUsageAhead, type AheadPress } from './use-usage-ahead';
import { asOf, sharePercent, usageLimitName, usageRingLabel } from './words';

/** The colour from 75%, `warn`, and from 90%, `over`, the ring's and a limit's bar's alike; none under them. */
function levelOf(share: number): 'warn' | 'over' | undefined {
  return share >= 0.9 ? 'over' : share >= 0.75 ? 'warn' : undefined;
}

interface UsageRingProps {
  /** The page's client of Agents, whose component this is and whose API it so calls. */
  agents: AgentsClient;
  press: Press;
  /** Where its popover stands in Esc's order, a number among pilot-ui's `LAYERS`. */
  layer: number;
}

/** The ring as a page mounts it. That the usage is followed is the page's to have, by `useUsageTold()`. */
export function UsageRing({ agents, press, layer }: UsageRingProps) {
  const usage = useUsage(agents);
  // The ring's, so that a press still shows as waiting in a popover closed and opened meanwhile.
  const aheadPress = useUsageAhead(agents, press);
  return <UsageButton usage={usage} {...aheadPress} layer={layer} />;
}

interface UsageButtonProps extends AheadPress {
  /** The week's usage; undefined until it is read. */
  usage: Usage | undefined;
  layer: number;
}

/** The ring and the popover it opens, its presses those on what may be pre-approved. */
export function UsageButton({ usage, onPress, held, layer }: UsageButtonProps) {
  const share = usage?.share ?? null;
  const ahead = usage?.ahead ?? null;
  return (
    <Popover
      label="The week’s usage"
      anchorClassName="usage-wrap"
      className="usage-pop"
      testId="shell.usage.popover"
      layer={layer}
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="usage-btn"
          aria-label={usageRingLabel(share)}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={toggle}
          data-testid="shell.usage"
        >
          <Ring share={share} stopsAt={usage?.stops_at ?? null} />
        </button>
      )}
    >
      <Figures limits={usage?.limits ?? []} products={usage?.products ?? []} takenAt={usage?.as_of ?? null} />
      {ahead !== null && <UsageAhead ahead={ahead} onPress={onPress} held={held} />}
    </Popover>
  );
}

// The ring in its 36 by 36 box: the middle of its band, the band's outer and inner edges, and where
// the notch starts, a hair inside the band.
const MIDDLE = 15.2;
const OUTER = 17.975;
const INNER = 12.425;
const NOTCH = 12.2;

/** The point at `radius` from the ring's centre, `share` of the way round from its start. */
function at(radius: number, share: number): string {
  const angle = 2 * Math.PI * share;
  return `${(18 + radius * Math.cos(angle)).toFixed(2)} ${(18 + radius * Math.sin(angle)).toFixed(2)}`;
}

/** The filled part's outline: its outer edge, its end, its inner edge back and its start. */
function outline(share: number): string {
  // An arc round to its own start is none.
  const end = Math.min(share, 0.9999);
  const large = end > 0.5 ? 1 : 0;
  return `M${at(OUTER, 0)} A${OUTER} ${OUTER} 0 ${large} 1 ${at(OUTER, end)} L${at(INNER, end)} A${INNER} ${INNER} 0 ${large} 0 ${at(INNER, 0)} Z`;
}

function Ring({ share, stopsAt }: { share: number | null; stopsAt: number | null }) {
  return (
    <svg className={clsx('usage', share !== null && levelOf(share))} viewBox="0 0 36 36" aria-hidden="true">
      <g transform="rotate(-90 18 18)">
        <circle className="track" cx="18" cy="18" r={MIDDLE} />
        {share !== null && share > 0 && (
          <>
            <circle className="arc" cx="18" cy="18" r={MIDDLE} pathLength={100} strokeDasharray={`${share * 100} 100`} data-testid="shell.usage.arc" />
            <path className="edge" d={outline(share)} />
          </>
        )}
        {stopsAt !== null && <path className="notch" d={`M${at(NOTCH, stopsAt)} L${at(18, stopsAt)}`} data-testid="shell.usage.notch" />}
      </g>
    </svg>
  );
}

interface FiguresProps {
  limits: Usage['limits'];
  products: Usage['products'];
  /** When they were taken, while the reading is stale. */
  takenAt: string | null;
}

function Figures({ limits, products, takenAt }: FiguresProps) {
  const today = useToday();
  return (
    <>
      <section data-testid="shell.usage.limits">
        <h3 data-testid="shell.usage.limits.heading">
          The plan’s limits
          {takenAt !== null && limits.length > 0 && `, ${asOf(takenAt, today)}`}
        </h3>
        {limits.length === 0 && (
          <p className="none" data-testid="shell.usage.none">
            No figures to show yet
          </p>
        )}
        {limits.map((limit, index) => (
          // The endpoint lists them by place and gives no key.
          <div key={index} className="usage-limit" data-testid="shell.usage.limit">
            <div className="usage-line">
              <span className="name" data-testid="shell.usage.limit.name">
                {usageLimitName(limit)}
              </span>
              {limit.resets_at !== null && <Resets at={limit.resets_at} today={today} />}
              <span className="pct" data-testid="shell.usage.limit.share">
                {sharePercent(limit.share)}
              </span>
            </div>
            <Bar share={limit.share} level={levelOf(limit.share)} />
          </div>
        ))}
      </section>
      {products.length > 0 && (
        <section data-testid="shell.usage.products">
          <h3>The week by product</h3>
          <div className="usage-products">
            {products.map((product, index) => (
              <div key={index} className="usage-product" data-testid="shell.usage.product">
                <span className="name" data-testid="shell.usage.product.name">
                  {product.name}
                </span>
                <Bar share={product.share} />
                <span className="pct" data-testid="shell.usage.product.share">
                  {sharePercent(product.share)}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

const MINUTE = 60_000;

/** When a limit resets: the endpoint's instant, a fraction of a second off the minute, to the nearest one. */
function Resets({ at: instant, today }: { at: string; today: string }) {
  const minute = new Date(Math.round(Date.parse(instant) / MINUTE) * MINUTE).toISOString();
  return (
    <span className="resets" data-testid="shell.usage.limit.resets">
      resets <Time at={minute} format={resetFormat(minute, today)} />
    </span>
  );
}

/** A share's bar, `level` its colour near the cap: a product's share of the week is no limit and has none. */
function Bar({ share, level }: { share: number; level?: 'warn' | 'over' }) {
  return (
    <span className={clsx('usage-bar', level)} data-testid="shell.usage.bar">
      <span style={{ width: `${Math.min(share, 1) * 100}%` }} />
    </span>
  );
}
