/**
 * The environments' editors, for a spec: environments of the worker's fleet whose VS Code is the
 * worker's fake editor (`codeproxy/internal/fakeeditor/`), behind KubeCoder's gate as it plays it,
 * and what arrived there, as the gate read it.
 */

import { expect, type Locator, type Page } from '@playwright/test';
import { FAKE_EDITOR_TOKEN } from './code-proxy';
import type { Controller } from './controller';
import { topPage } from './framed-page';
import { makeUnique } from './helpers';

/** An environment whose editor a spec opens. */
interface Editor {
  id: string;
  name: string;
  /** Its editor's path on Pilot's origin. */
  path: string;
}

/** A request as it arrived at the gate: its headers but the gate's token, which `admitted` is the check of. */
interface Arrival {
  method: string;
  target: string;
  host: string;
  header: Record<string, string[]>;
  admitted: boolean;
}

export class Editors {
  /** The fake editor's page: its environment's id, its WebSocket's state, and a message sent over it and back. */
  readonly environment: Locator;
  readonly socket: Locator;
  readonly message: Locator;
  readonly send: Locator;
  readonly echoes: Locator;

  constructor(
    private readonly page: Page,
    private readonly controller: Controller,
    private readonly fakeEditorUrl: string,
  ) {
    const tab = topPage(page);
    this.environment = tab.getByTestId('fake-editor.environment');
    this.socket = tab.getByTestId('fake-editor.socket');
    this.message = tab.getByTestId('fake-editor.message');
    this.send = tab.getByTestId('fake-editor.send');
    this.echoes = tab.getByTestId('fake-editor.echoes').getByRole('listitem');
  }

  /** A fresh environment, running, with an editor that is not. */
  async none(): Promise<Editor> {
    const id = makeUnique('example-editor');
    const name = `Example ${id}`;
    await this.controller.addEnvironment(id, 'example/Example', { name });
    return { id, name, path: `/code/${id}` };
  }

  /** A fresh environment whose editor runs. */
  async running(): Promise<Editor> {
    const editor = await this.none();
    await this.controller.setEditor(editor.id, { address: new URL(this.fakeEditorUrl).host, token: FAKE_EDITOR_TOKEN });
    return editor;
  }

  /** The requests that arrived for the environment's editor, its WebSocket's opening among them, the oldest first. */
  async arrivals({ path }: Editor): Promise<Arrival[]> {
    const response = await this.page.request.get(`${this.fakeEditorUrl}/fake/arrivals`);
    expect(response.status(), await response.text()).toBe(200);
    return ((await response.json()) as Arrival[]).filter(({ target }) => target === path || target.startsWith(`${path}/`));
  }
}
