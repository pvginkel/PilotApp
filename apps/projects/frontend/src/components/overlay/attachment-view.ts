/** How an attachment's body is shown, by the type it was stored with (F28.5). */

/** The raster images the stream serves inline as themselves (attachment_service.py's `RASTER_IMAGES`). */
const RASTER_IMAGES = new Set(['image/avif', 'image/bmp', 'image/gif', 'image/jpeg', 'image/png', 'image/webp']);

export type AttachmentView = 'markdown' | 'image' | 'svg' | 'text' | 'file';

/** The view of an attachment stored with the type. */
export function viewOf(contentType: string): AttachmentView {
  const essence = contentType.split(';')[0].trim().toLowerCase();
  if (essence === 'text/markdown') return 'markdown';
  if (RASTER_IMAGES.has(essence)) return 'image';
  if (essence === 'image/svg+xml') return 'svg';
  // The stream serves every text but HTML as plain text.
  if (essence.startsWith('text/') && essence !== 'text/html') return 'text';
  return 'file';
}
