/** Says of where it is drawn whether that is in view, as all that goes by `useInView()` has it. */

import { useInView } from 'pilot-ui';

export const SaysInView = () => <output data-testid="in-view">{useInView() ? 'in view' : 'out of view'}</output>;
