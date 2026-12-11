/**
 * The Environments popup's icons (F177.1, F177.4, F177.6): KubeCoder's icon, its VS Code extension's
 * activity-bar icon, a hexagon with a cube inside and a node at three corners, at its own 1.5
 * stroke, which fills its nodes' rings; a row's state, KubeCoder's codicon in the app's icon set
 * (its `vscode-desktop/lib/env-row.ts`, `statusIcon()`), coloured by the state, its codicon's name
 * on `data-icon`; and Stop's codicon, `debug-stop`, a square smaller than Lucide's.
 */

import type { ComponentType, SVGAttributes } from 'react';
import { CirclePlay, CircleStop, CircleX, LoaderCircle, Monitor, MonitorPlay, Trash2, TriangleAlert } from 'lucide-react';
import type { FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';

const KUBECODER = [
  'M12 2 20.66 7v10L12 22 3.34 17V7z',
  'M12 1a1 1 0 1 0 0 2a1 1 0 1 0 0-2',
  'M3.34 16a1 1 0 1 0 0 2a1 1 0 1 0 0-2',
  'M20.66 16a1 1 0 1 0 0 2a1 1 0 1 0 0-2',
  'M12 6.5 16.76 9.25v5.5L12 17.5 7.24 14.75v-5.5z',
  'M7.24 9.25 12 12l4.76-2.75M12 12v5.5',
];

/** The codicon `tools`: Lucide's wrench crossed with a screwdriver, as the mockup draws it. */
const TOOLS = [
  'M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z',
  'M3 3l10 10',
  'M13.99 12.01 21.49 19.51a1.4 1.4 0 0 1-1.98 1.98L12.01 13.99z',
];

/** The codicon `debug-stop`: a square, 12 of the icon's 24 across. */
const DEBUG_STOP = ['M6 6h12v12H6z'];

type Status = FleetEnvironment['status'];
type Icon = ComponentType<SVGAttributes<SVGSVGElement>>;

function Paths({ paths, strokeWidth = 2, ...props }: SVGAttributes<SVGSVGElement> & { paths: readonly string[] }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" {...props}>
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}

export function KubeCoderIcon() {
  return <Paths paths={KUBECODER} strokeWidth={1.5} className="icon" aria-hidden="true" />;
}

const Tools: Icon = (props) => <Paths paths={TOOLS} {...props} />;

export const DebugStop: Icon = (props) => <Paths paths={DEBUG_STOP} {...props} />;

/** The state's codicon, its icon and its colour. */
const STATE_ICONS: Record<Status, [string, Icon, string]> = {
  provisioning: ['tools', Tools, 'blue'],
  starting: ['play-circle', CirclePlay, 'blue'],
  running: ['vm-running', MonitorPlay, 'green'],
  stopping: ['stop-circle', CircleStop, 'blue'],
  stopped: ['vm-outline', Monitor, 'grey'],
  deleting: ['trash', Trash2, 'blue'],
  error: ['error', CircleX, 'red'],
};

/**
 * A Start or a Retry waiting on KubeCoder's answer, while the row still reads stopped or in error,
 * turns the loader in the stopped grey, under reduced motion too; a running one carrying a warning
 * takes the warning's triangle, in yellow; every other the state's.
 */
export function EnvStateIcon({ environment, starting }: { environment: FleetEnvironment; starting: boolean }) {
  const { status } = environment;
  if (starting && (status === 'stopped' || status === 'error')) {
    return <LoaderCircle className="icon ek-state grey animate-spin" aria-hidden="true" data-icon="loading~spin" />;
  }
  const warned = status === 'running' && environment.issues.some((issue) => issue.severity === 'warning');
  const [name, Glyph, tone]: [string, Icon, string] = warned ? ['warning', TriangleAlert, 'yellow'] : STATE_ICONS[status];
  return <Glyph className={cn('icon ek-state', tone)} aria-hidden="true" data-icon={name} />;
}
