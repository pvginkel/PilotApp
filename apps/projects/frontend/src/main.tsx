import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { connectToShell } from 'pilot-core-frame'
import { sharePresses, startSize, startTheme } from 'pilot-ui'
import './index.css'
import App from './App.tsx'
import { isTestMode } from '@/lib/config/test-mode'
import { handInFrame } from '@/lib/frame'
import { setupConsolePolicy } from '@/lib/test/console-policy'
import { setupErrorInstrumentation } from '@/lib/test/error-instrumentation'
import { setupRouterInstrumentation } from '@/lib/test/router-instrumentation'
import { routerIn } from './router'

// Setup test mode infrastructure
if (isTestMode()) {
  setupConsolePolicy();
  setupErrorInstrumentation();
}

// The page stands in the shell's frame, and draws nothing before the shell has answered. It has the shell's theme and
// size, from before anybody sees it. The tab has the title of index.html, and a phone has of the shell's parts what a
// screen asks for once it is drawn (use-shell-parts.ts).
const frame = await connectToShell({ address: '/projects', page: '/ui/projects' }, ({ theme, size, presses }) => {
  startTheme(theme);
  startSize(size);
  sharePresses(presses);
  return { title: document.title, navigation: false };
});
handInFrame(frame);

const router = routerIn(frame);

// Setup router instrumentation in test mode
if (isTestMode()) {
  setupRouterInstrumentation(router);
}

createRoot(document.getElementById('root')!).render(
  (
    import.meta.env.DEV || import.meta.env.VITE_TEST_MODE ? (
      <StrictMode>
        <App router={router} />
      </StrictMode>
    ) : (
      <App router={router} />
    )
  )
)
