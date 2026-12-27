const DEFAULT_BACKEND_URL = 'http://localhost:3521';

export function getBackendUrl(): string {
  return process.env.BACKEND_URL || DEFAULT_BACKEND_URL;
}

export { DEFAULT_BACKEND_URL };
