/** Starts the tiny app's page, for whichever app its own route names, with a router on the history that the shell has. */

import { createRoot } from 'react-dom/client';
import { createRootRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import { connectToShell } from 'pilot-core-frame';
import { sharePresses, startSize, startTheme } from 'pilot-ui';
import { sayAnotherVersion } from './another-version';
import './page.css';
import { Page } from './page';
import { wantsAt } from './wants';

const name = window.location.pathname.split('/')[2];

if (document.documentElement.dataset.answers === 'strangely') await sayAnotherVersion();

const frame = await connectToShell({ address: `/${name}`, page: `/ui/${name}` }, ({ theme, size, presses, history }) => {
  startTheme(theme);
  startSize(size);
  sharePresses(presses);
  return wantsAt(name, history.location.pathname);
});

// Every address has the one page.
const page = () => <Page name={name} frame={frame} />;
const routeTree = createRootRoute({ component: page, notFoundComponent: () => null });

createRoot(document.getElementById('root')!).render(<RouterProvider router={createRouter({ routeTree, history: frame.history })} />);
