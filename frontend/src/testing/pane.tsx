/** A pane that scrolls, with its drawn scrollbar beside it, as the app's panes have it. */

import { useRef, type CSSProperties } from 'react';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { mount } from '@/testing/mount';

export const VIEW = 400;

/** What holds the pane and its bar, 400px a side in the window's middle. */
const HOLDER: CSSProperties = { position: 'relative', width: VIEW, height: VIEW, margin: '100px auto', display: 'flex', flexDirection: 'column' };

/** A pane on `content` pixels of lines, a link among them. */
function Pane({ content, holder }: { content: number; holder?: CSSProperties }) {
  const view = useRef<HTMLDivElement>(null);
  return (
    <div data-testid="box" style={{ ...HOLDER, ...holder }}>
      <div ref={view} className="scroll-view" style={{ overflowY: 'auto' }} data-testid="pane">
        <div data-testid="content" style={{ height: content, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end' }}>
          <p>A few lines of the pane</p>
          <a href="#line">One of them</a>
        </div>
      </div>
      <ScrollBar view={view} testId="bar" />
    </div>
  );
}

/** The pane at its end, as a timeline opens, with its bar; `holder`'s styles over those of what holds the two. */
export async function opened(content: number, holder?: CSSProperties) {
  const screen = await mount(<Pane content={content} holder={holder} />);
  const [pane, bar, thumb] = ['pane', 'bar', 'bar.thumb'].map((testId) => screen.getByTestId(testId));
  const view = pane.element();
  if (view.scrollHeight > view.clientHeight) {
    // The bar has heard of it, and shows for its moment, once this answers.
    const scrolled = new Promise((done) => view.addEventListener('scroll', done, { once: true }));
    view.scrollTop = view.scrollHeight;
    await scrolled;
  }
  const opacity = () => getComputedStyle(bar.element()).opacity;
  /** The thumb's top and its middle, down the track; and the middle of the strip, across the window. */
  const at = () => {
    const [track, grip] = [bar, thumb].map((each) => each.element().getBoundingClientRect());
    return { x: track.x + track.width / 2, top: grip.y - track.y, middle: grip.y + grip.height / 2, track, grip };
  };
  return { screen, pane, bar, thumb, view, opacity, at };
}
