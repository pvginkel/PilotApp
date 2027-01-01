#!/bin/bash

# Frontend testing server script for Playwright integration.
# Runs the Vite dev server, pre-bundling into the VITE_CACHE_DIR its caller
# gives it (tests/support/process/servers.ts), or, with --preview, `vite
# preview` on dist/: a production build made with `VITE_TEST_MODE=true pnpm
# build`, so the Playwright bridges are in it.

set -euo pipefail

HOST="127.0.0.1"
PORT="3100"
PREVIEW_MODE=false

print_usage() {
  cat <<'EOF'
Usage: testing-server.sh [--host HOST] [--port PORT] [--preview]
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host)
      if [[ -z "${2:-}" ]]; then
        echo "Error: --host requires a value." >&2
        print_usage
        exit 1
      fi
      HOST="$2"
      shift 2
      ;;
    --port)
      if [[ -z "${2:-}" ]]; then
        echo "Error: --port requires a value." >&2
        print_usage
        exit 1
      fi
      PORT="$2"
      shift 2
      ;;
    --preview)
      PREVIEW_MODE=true
      shift
      ;;
    --help|-h)
      print_usage
      exit 0
      ;;
    *)
      echo "Error: Unknown argument: $1" >&2
      print_usage
      exit 1
      ;;
  esac
done

echo "Starting frontend testing server..." >&2
echo "Setting VITE_TEST_MODE=true" >&2
echo "Host: ${HOST}" >&2
echo "Port: ${PORT}" >&2

# Ensure the dev server proxies API calls to the Playwright backend.
if [ -z "${BACKEND_URL:-}" ]; then
  export BACKEND_URL=http://localhost:5100
  echo "Using default BACKEND_URL=${BACKEND_URL}" >&2
else
  echo "Using BACKEND_URL=${BACKEND_URL}" >&2
fi

export VITE_TEST_MODE=true
export NODE_ENV=test

# Vite directly: `pnpm exec` would leave a resident pnpm wrapper as its parent.
if [ "${PREVIEW_MODE}" = "true" ]; then
  # A plain `pnpm build` leaves the Playwright bridges out, and every spec
  # would time out waiting for them.
  if ! grep -rqs --include='*.js' '__playwright_emitTestEvent' dist; then
    echo "Error: --preview needs dist/ from 'VITE_TEST_MODE=true pnpm build'." >&2
    exit 1
  fi
  echo "Preview mode: serving the production build in dist/" >&2
  exec node_modules/.bin/vite preview --host "${HOST}" --port "${PORT}" --strictPort --mode test
fi

exec node_modules/.bin/vite --host "${HOST}" --port "${PORT}" --strictPort --mode test
