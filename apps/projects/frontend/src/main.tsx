import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { connectToShell } from 'pilot-core-frame'
import { sharePresses } from 'pilot-ui'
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

// The page stands in the shell's frame, and draws nothing before the shell has answered. The tab has the title of
// index.html, and a phone's navigation is the app's own.
const frame = await connectToShell({ address: '/projects', page: '/ui/projects' }, ({ presses }) => {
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
