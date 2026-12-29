// Whose each file of src/ is, the dashboard's or the main app's, and the imports from one to the other
// that lint lets be (the rules: eslint.app.crossings.js).
//
// DASHBOARD and SHARED name files by their paths below src/, without .ts or .tsx, and folders with a
// slash at their end. WHAT NEITHER NAMES IS THE MAIN APP'S. A unit test goes by its name without .test,
// .browser.test or .touch.test: so it is on its module's side, and one with no module is named like any file.
//
// A file that is new, or changes sides, gets its line there. The exceptions, FROM_DASHBOARD and
// INTO_DASHBOARD, only get fewer: a line goes with its import, and none is added.

/** The dashboard's own. */
export const DASHBOARD = [
  'components/dashboard/',
  'lib/dashboard/',
  'hooks/use-by-counts',
  'hooks/use-call-reads',
  'hooks/use-call-selection',
  'hooks/use-chart-box',
  'hooks/use-chart-pointer',
  'hooks/use-chart-window',
  'hooks/use-dashboard-view',
  'hooks/use-drawer',
  'hooks/use-drills',
  'hooks/use-focus',
  'hooks/use-kept-scroll', // the boxes of a view tab
  'hooks/use-measure-heads',
  'hooks/use-measure-heads-series', // a unit test alone
  'hooks/use-reader-folds',
  'hooks/use-reader-scroll',
  'hooks/use-reader-texts',
  'hooks/use-selected-row',
  'hooks/use-series-events',
  'hooks/use-value-labels',
  'hooks/use-view-tabs',
  'hooks/use-view-words',
  'hooks/use-view-writes',
  'hooks/use-walk-reads',
  'hooks/use-windowing',
  'testing/chart-pointer',
  'testing/dash',
  'testing/dashboard',
  'testing/dashboard-series',
  'testing/drawer',
  'testing/items', // the drawer's list
  'testing/plot',
  'testing/reader',
  'testing/scope',
  'testing/tip-lines',
]

/** Used by both, and neither's own. */
export const SHARED = [
  'components/primitives/',
  'components/shared/',
  'components/ui/',
  'contexts/',
  'lib/api/',
  'lib/config/',
  'lib/test/',
  'lib/utils/',
  'types/',
  'hooks/use-dismiss',
  'hooks/use-self',
  'hooks/use-side-width', // the side panel's and the drawer's
  'hooks/use-sse-task', // the dashboard's alone to use, and of any task
  'hooks/use-toast',
  'lib/file-size',
  'lib/keys',
  'lib/sign-in',
  'lib/swallow', // the dashboard's alone to use, and of any drag
  'lib/utils',
  'lib/zoom',
  'testing/boxes',
  'testing/clipboard',
  'testing/clock',
  'testing/colours',
  'testing/mount',
  'testing/own',
  'testing/people',
  'testing/shell-keys',
  'testing/size',
]

/** Files of the dashboard's, each with one of the main app's that it imports. */
export const FROM_DASHBOARD = [
  'components/dashboard/dashboard-screen -> hooks/use-screens',
  'components/dashboard/drawer-divider -> lib/browser-state',
  'components/dashboard/reader-texts -> components/chat/quote-chip',
  'components/dashboard/reader-texts -> lib/chat/quotes',
  'hooks/use-call-reads -> hooks/use-screens',
  'hooks/use-chart-window -> hooks/use-screens',
  'hooks/use-focus -> hooks/use-screens',
  'hooks/use-kept-scroll -> lib/browser-state',
  'hooks/use-view-tabs -> lib/browser-state',
  'hooks/use-view-tabs -> lib/screens',
  'hooks/use-view-tabs.browser.test -> lib/browser-state',
  'lib/dashboard/address -> lib/screens',
  'lib/dashboard/tab-face -> lib/browser-state',
]

/** Files of the main app's or shared ones, each with one of the dashboard's that it imports. */
export const INTO_DASHBOARD = [
  'routes/_shell -> components/dashboard/dashboard-screen',
]
