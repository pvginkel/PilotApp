/** A file's size as a person reads it: bytes, then KB and MB to a tenth. */

const SIZE = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 1 });

export function sizeOf(bytes: number): string {
  if (bytes < 1024) return bytes === 1 ? '1 byte' : `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${SIZE.format(bytes / 1024)} KB`;
  return `${SIZE.format(bytes / (1024 * 1024))} MB`;
}
