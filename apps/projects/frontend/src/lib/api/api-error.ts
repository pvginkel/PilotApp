import { parseApiError } from '@/lib/utils/error-parsing';

/**
 * Wrap API error payloads in a proper Error subclass so unhandled rejections
 * surface meaningful messages and preserve structured details.
 */
export class ApiError extends Error {
  status?: number;
  details?: unknown;
  raw: unknown;

  constructor(raw: unknown) {
    super(parseApiError(raw));
    this.name = 'ApiError';
    this.raw = raw;

    if (typeof raw === 'object' && raw !== null) {
      const maybeObject = raw as Record<string, unknown>;

      if (typeof maybeObject.status === 'number') {
        this.status = maybeObject.status;
      }

      if ('details' in maybeObject) {
        this.details = maybeObject.details;
      }
    }

    // Preserve the original payload for debugging
    this.cause = raw;

    if (Error.captureStackTrace) {
      Error.captureStackTrace(this, ApiError);
    }
  }
}

/**
 * Convert an unknown error payload into a proper Error instance.
 * When a numeric `status` is provided (typically from `response.status`),
 * it is attached to the resulting error for downstream consumers.
 */
export function toApiError(error: unknown, status?: number): Error {
  if (error instanceof Error) {
    // If we have a status, attach it to the existing error
    if (status !== undefined) {
      (error as Error & { status?: number }).status = status;
    }
    return error;
  }
  const apiError = new ApiError(error);
  // Override status from response if provided (more reliable than parsing body)
  if (status !== undefined) {
    apiError.status = status;
  }
  return apiError;
}
