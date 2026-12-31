/** Starts the tiny app's page, for whichever app its own route names. */

import { createRoot } from 'react-dom/client';
import { connectToShell } from 'pilot-core-frame';
import './page.css';
import { Page } from './page';

const name = window.location.pathname.split('/')[2];

const frame = await connectToShell({ address: `/${name}`, page: `/ui/${name}` });

createRoot(document.getElementById('root')!).render(<Page name={name} frame={frame} />);
