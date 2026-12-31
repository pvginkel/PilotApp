/**
 * The app's frame, which fills the window at every step of the UI's size, off a phone and on one, with
 * no scroll and no gap: the side column off a phone, and the home's tab line on one, end where the
 * window does. That the app's screens stand in it is tests/shell/size.spec.ts's.
 */

import { FolderKanban, MessageSquareText } from 'lucide-react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { TabLine } from 'pilot-ui';
import { DeskBody } from '@/components/shell/desk-frame';
import { HomeHeadFrame } from '@/components/shell/home-head';
import { PhoneBody } from '@/components/shell/phone-frame';
import { TopBarFrame } from '@/components/shell/top-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import { usePageListWidth } from '@/hooks/use-list-width';
import { boxOf, FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

const none = () => Promise.reject(new Error('An overrule was made'));

/** More projects than the window holds. */
const PROJECTS = Array.from({ length: 60 }, (_, index) => <p key={index}>{`Project ${index + 1}`}</p>);

/** The frame off a phone (desk-frame.tsx), the side column at the lists' width. */
function Desk() {
  usePageListWidth();
  return (
    <>
      <TopBarFrame conditions={[]} onOverrule={none} menu={null} />
      <DeskBody away={false} drawer={null} list={PROJECTS}>
        {null}
      </DeskBody>
    </>
  );
}

/** The frame on a phone, its home in it (phone-home.tsx). */
const Phone = () => (
  <PhoneBody conditions={[]} onOverrule={none} away={false}>
    <div className="home">
      <HomeHeadFrame menu={null} />
      <div className="scroll-frame">
        <nav className="home-list scroll-view">{PROJECTS}</nav>
      </div>
      <TabLine
        label="Pilot's screens"
        tabs={[
          { key: 'projects', name: 'Projects', icon: FolderKanban },
          { key: 'chat', name: 'Chat', icon: MessageSquareText },
        ]}
        shown="projects"
        onTab={() => undefined}
        keyboardUp={false}
        testId="home.tabs"
      />
    </div>
  </PhoneBody>
);

for (const { where, width, height, Screens, foot } of [
  { where: 'off a phone', width: 1280, height: 720, Screens: Desk, foot: 'shell.side' },
  { where: 'on a phone', width: 390, height: 844, Screens: Phone, foot: 'home.tabs' },
]) {
  test(`The app’s frame fills the window at every step ${where}, with no scroll and no gap`, async () => {
    await page.viewport(width, height);
    const screen = await mount(
      <WindowFrame>
        <div className="screen-stack">
          <Screens />
        </div>
      </WindowFrame>,
    );
    for (const [step, zoom] of [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30].entries()) {
      pickSize(step);
      expect(Number(getComputedStyle(document.documentElement).zoom)).toBeCloseTo(zoom, 5);
      expect(fromTheWindow(screen.getByTestId('app-shell.root'))).toEqual(FILLED);
      expect(boxOf(screen.getByTestId(foot)).bottom).toBeCloseTo(height, 0);
    }
  });
}
