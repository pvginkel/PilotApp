/** The tooltip of a row of the Environments popup (F177.5), KubeCoder's hover; the row is components/environments/env-popup.browser.test.tsx's. */

import { describe, expect, test } from 'vitest';
import { environmentTooltip } from '@/lib/env-row';
import { environment } from '@/testing/fleet';

const lines = (...of: Parameters<typeof environment>) => environmentTooltip(environment(...of)).split('\n');

describe('A row’s tooltip is KubeCoder’s hover, in its order', () => {
  const tip = environment('env-1', {
    name: 'Tip',
    repo: 'example/Tooltip',
    managed_by: 'pilot',
    issues: [{ severity: 'warning', title: 'Its worker is outdated', detail: 'Restart it to take the new one', time: '2026-12-09T14:02:31Z' }],
    setup: {
      overall: 'running',
      steps: [
        { command: 'uv sync', status: 'succeeded', output_tail: '' },
        { command: 'cd /work/Tooltip && kc project setup', status: 'running', output_tail: '' },
      ],
    },
    ports: [{ name: 'frontend', port: 3500, url: 'https://tooltip.example.invalid/' }],
    services: [{ name: 'postgres', exposed_ports: [{ port: 5432, url: null }] }],
  });
  const HEAD = ['Running', 'Tip', 'env-1', 'example/Tooltip · main · default', 'Managed by pilot'];
  const ISSUE = 'Warning: Its worker is outdated — Restart it to take the new one (2026-12-09 14:02 UTC)';
  const PORTS = ['• frontend :3500 — https://tooltip.example.invalid/', '• postgres :5432: :5432'];

  test('the state, the name, the id, the repository, who manages it, its issue, its setup and, while it runs, its ports', () => {
    expect(environmentTooltip(tip).split('\n')).toEqual([...HEAD, ISSUE, 'Setup running: cd /work/Tooltip && kc project setup', ...PORTS]);
  });

  test('the controller’s reason after the state, and the id alone where it has no name', () => {
    expect(lines('env-2', { name: null, status: 'starting', status_reason: 'Starting pod' })).toEqual([
      'Starting… — Starting pod',
      'env-2',
      'example/Example · main · default',
    ]);
  });

  test('the recovery mode with the state, no ref where it has none, and an error', () => {
    const issues = [{ severity: 'error' as const, title: 'The pod cannot start', detail: 'Its container keeps crashing', time: null }];
    expect(lines('env-3', { name: 'Broken', status: 'error', status_reason: 'Its container keeps crashing', mode: 'recovery', ref: null, issues })).toEqual([
      'Error · Recovery mode — Its container keeps crashing',
      'Broken',
      'env-3',
      'example/Example · default',
      'Error: The pod cannot start — Its container keeps crashing',
    ]);
  });

  test('the setup as it ended: each failed step’s command and its output’s tail, or that it succeeded', () => {
    const failed = [
      { command: 'uv sync', status: 'failed' as const, output_tail: 'error: no lock file' },
      { command: 'pnpm install', status: 'succeeded' as const, output_tail: '' },
    ];
    expect(environmentTooltip({ ...tip, setup: { overall: 'failed', steps: failed } }).split('\n')).toEqual([
      ...HEAD,
      ISSUE,
      'Setup failed:',
      '• uv sync',
      'error: no lock file',
      ...PORTS,
    ]);
    expect(environmentTooltip({ ...tip, setup: { overall: 'succeeded', steps: [failed[1]!] } }).split('\n')).toEqual([...HEAD, ISSUE, 'Setup succeeded', ...PORTS]);
  });

  test('its ports only while it runs', () => {
    expect(environmentTooltip({ ...tip, status: 'stopping', setup: null }).split('\n')).toEqual(['Stopping…', ...HEAD.slice(1), ISSUE]);
  });
});
