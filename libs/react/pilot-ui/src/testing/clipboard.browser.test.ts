import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { copies } from './clipboard';

const asItem = (text: string, html: string) =>
  new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) });

test('a copy is read from its write, its text and its HTML', async () => {
  const copied = copies();
  void navigator.clipboard.writeText('Plug it in.');
  expect(await copied.text()).toBe('Plug it in.');

  void navigator.clipboard.write([asItem('Pack the tent.', '<b>Pack</b> the tent.')]);
  expect(await copied.text()).toBe('Pack the tent.');
  expect(await copied.html()).toBe('<b>Pack</b> the tent.');
});

test('a copy that the browser refuses is refused', async () => {
  await commands.refuseClipboard();
  await expect(navigator.clipboard.writeText('Plug it in.')).rejects.toThrow();
});
