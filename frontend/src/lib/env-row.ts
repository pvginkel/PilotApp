/**
 * What a row of the Environments popup says beyond its label (F177.5): its tooltip, KubeCoder's
 * hover (its `vscode-desktop/lib/env-row.ts`, `environmentTooltip()`), as plain text, in its order.
 * The state word, the recovery mode and the controller's reason; the name, and the id where a name
 * is set; the repository, the ref and the profile; the client that manages it; each issue; the
 * setup; while it runs, its ports and its services' exposed ports. KubeCoder's dot for the window's
 * own environment and the hover's Headlamp link have no place here.
 */

import { labelOf, type FleetEnvironment } from '@/lib/fleet';

type Status = FleetEnvironment['status'];
type Issue = FleetEnvironment['issues'][number];
type Setup = NonNullable<FleetEnvironment['setup']>;

/** The state's word, KubeCoder's. */
const STATUS_WORDS: Record<Status, string> = {
  provisioning: 'Provisioning',
  running: 'Running',
  stopping: 'Stopping…',
  stopped: 'Stopped',
  starting: 'Starting…',
  deleting: 'Deleting…',
  error: 'Error',
};

const ISSUE_WORDS: Record<Issue['severity'], string> = { error: 'Error', warning: 'Warning' };

/** An issue's recorded time, in UTC: "2026-12-09 14:02 UTC". */
function issueTime(value: string): string {
  const at = new Date(value);
  const pad = (part: number) => String(part).padStart(2, '0');
  return `${at.getUTCFullYear()}-${pad(at.getUTCMonth() + 1)}-${pad(at.getUTCDate())} ${pad(at.getUTCHours())}:${pad(at.getUTCMinutes())} UTC`;
}

/** "Warning: <title> — <detail>", with the time it was recorded where it has one. */
function issueLine(issue: Issue): string {
  const detail = issue.detail ? ` — ${issue.detail}` : '';
  const time = issue.time ? ` (${issueTime(issue.time)})` : '';
  return `${ISSUE_WORDS[issue.severity]}: ${issue.title}${detail}${time}`;
}

/**
 * The setup: the step running, else whether it succeeded, else each failed step's command and the
 * tail of its output. A step running decides, since a setup goes on past a step that failed.
 */
function setupLines(setup: Setup): string[] {
  const running = setup.steps.find((step) => step.status === 'running');
  if (running !== undefined) return [`Setup running: ${running.command}`];
  if (setup.overall === 'succeeded') return ['Setup succeeded'];
  const failed = setup.steps.filter((step) => step.status === 'failed');
  if (failed.length === 0) return ['Setup failed'];
  return ['Setup failed:', ...failed.flatMap((step) => [`• ${step.command}`, ...(step.output_tail ? [step.output_tail] : [])])];
}

/** The ports its repository exposes, then each service's: "• frontend :3500 — https://…". */
function portLines(environment: FleetEnvironment): string[] {
  const entries = [
    ...environment.ports.map((port) => ({ label: `${port.name} :${port.port}`, url: port.url, port: port.port })),
    ...environment.services.flatMap((service) =>
      service.exposed_ports.map((exposed) => ({ label: `${service.name} :${exposed.port}`, url: exposed.url, port: exposed.port })),
    ),
  ];
  return entries.map(({ label, url, port }) => {
    if (url !== null && (url.startsWith('http://') || url.startsWith('https://'))) return `• ${label} — ${url}`;
    return url !== null ? `• ${label}: ${url}` : `• ${label}: :${port}`;
  });
}

/** The row's whole tooltip, a line each. */
export function environmentTooltip(environment: FleetEnvironment): string {
  const recovery = environment.mode === 'recovery' ? ' · Recovery mode' : '';
  const reason = environment.status_reason ? ` — ${environment.status_reason}` : '';
  const label = labelOf(environment);
  const ref = environment.ref ? ` · ${environment.ref}` : '';
  return [
    `${STATUS_WORDS[environment.status]}${recovery}${reason}`,
    label,
    ...(label !== environment.env_id ? [environment.env_id] : []),
    `${environment.repo}${ref} · ${environment.profile}`,
    ...(environment.managed_by !== null ? [`Managed by ${environment.managed_by}`] : []),
    ...environment.issues.map(issueLine),
    ...(environment.setup !== null ? setupLines(environment.setup) : []),
    ...(environment.status === 'running' ? portLines(environment) : []),
  ].join('\n');
}
