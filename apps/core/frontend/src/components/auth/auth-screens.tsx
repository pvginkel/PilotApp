/**
 * The screens that stand in the page's place until somebody is signed in who may see it, each as high as the
 * window: a blank one while nobody can say, one for an account without the role and one for an error.
 */

import { Button } from '@/components/primitives/button';

export function AuthLoading() {
  return <div className="h-window w-full bg-background" data-testid="auth.gate.loading" />;
}

/** What went wrong, by the status that Core answered, undefined for none: of the server or the way to it, never of the sign-in. */
function getErrorDisplay(status: number | undefined): { title: string; description: string } {
  // Network errors (no status) - connection failed entirely
  if (status === undefined) {
    return {
      title: 'Connection Error',
      description: 'Unable to connect to the server. Please check your network connection.',
    };
  }

  // 502 Bad Gateway - backend service is down
  if (status === 502) {
    return {
      title: 'Server Unavailable',
      description: 'The server is currently unavailable. Please try again shortly.',
    };
  }

  // 503 Service Unavailable
  if (status === 503) {
    return {
      title: 'Service Unavailable',
      description: 'The service is temporarily unavailable. Please try again shortly.',
    };
  }

  // 504 Gateway Timeout
  if (status === 504) {
    return {
      title: 'Server Timeout',
      description: 'The server took too long to respond. Please try again.',
    };
  }

  // Other 5xx errors
  if (status >= 500) {
    return {
      title: 'Server Error',
      description: 'The server encountered an error. Please try again later.',
    };
  }

  // Fallback for unexpected error types
  return {
    title: 'Connection Error',
    description: 'An unexpected error occurred. Please try again.',
  };
}

/** For an account without the role, which can do nothing but sign out. */
export function AuthForbidden({ onLogout }: { onLogout: () => void }) {
  return (
    <div
      className="flex h-window w-full items-center justify-center bg-background"
      data-testid="auth.gate.forbidden"
    >
      <div className="flex max-w-md flex-col items-center gap-4 rounded-lg border border-border bg-card p-8 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-muted">
          <svg
            className="h-6 w-6 text-muted-foreground"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            {/* Lock icon */}
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
            />
          </svg>
        </div>
        <h2 className="text-lg font-semibold text-foreground">No Access</h2>
        <p className="text-base text-muted-foreground">
          Your account is not authorized to use this application. Please contact your administrator to request access.
        </p>
        <Button
          variant="outline"
          onClick={onLogout}
          data-testid="auth.gate.forbidden.logout"
        >
          Log Out
        </Button>
      </div>
    </div>
  );
}

/** For a page that can't say who is signed in, and may ask again. */
export function AuthError({ status, onRetry }: { status: number | undefined; onRetry: () => void }) {
  const { title, description } = getErrorDisplay(status);

  return (
    <div
      className="flex h-window w-full items-center justify-center bg-background"
      data-testid="auth.gate.error"
    >
      <div className="flex max-w-md flex-col items-center gap-4 rounded-lg border border-border bg-card p-8 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-destructive/20">
          <svg
            className="h-6 w-6 text-destructive"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
            />
          </svg>
        </div>
        <h2 className="text-lg font-semibold text-foreground">{title}</h2>
        <p className="text-base text-muted-foreground">{description}</p>
        <Button
          variant="primary"
          onClick={onRetry}
          data-testid="auth.gate.error.retry"
        >
          Retry
        </Button>
      </div>
    </div>
  );
}
