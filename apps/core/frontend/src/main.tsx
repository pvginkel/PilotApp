import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { leaveTheFrame } from '@/lib/leave-the-frame'
import { isTestMode } from '@/lib/config/test-mode'
import { setupConsolePolicy } from '@/lib/test/console-policy'
import { setupErrorInstrumentation } from '@/lib/test/error-instrumentation'

// Setup test mode infrastructure
if (isTestMode()) {
  setupConsolePolicy();
  setupErrorInstrumentation();
}

if (window.parent !== window) {
  // An app's frame, where the page has nothing to draw.
  void leaveTheFrame()
} else {
  createRoot(document.getElementById('root')!).render(
    import.meta.env.DEV || import.meta.env.VITE_TEST_MODE ? (
      <StrictMode>
        <App />
      </StrictMode>
    ) : (
      <App />
    )
  )
}
