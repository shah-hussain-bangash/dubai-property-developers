import sharp from 'sharp';
import {rasterMime} from './agentPropertyStore';

export const PHOTO_PREVIEW_WIDTHS = [160, 320, 640] as const;
export type PhotoPreviewWidth = typeof PHOTO_PREVIEW_WIDTHS[number];
let active = false;

/** Ephemeral, bounded conversion only. The caller must authorize the original first. */
export async function privatePhotoPreview(bytes: Buffer, width: PhotoPreviewWidth): Promise<Buffer | null> {
  if (active || !PHOTO_PREVIEW_WIDTHS.includes(width)) return null;
  active = true;
  try {
    rasterMime(bytes);
    const image = sharp(bytes, {limitInputPixels: 16_000_000, failOn: 'error', sequentialRead: true, pages: 1});
    const metadata = await image.metadata();
    if (!['jpeg', 'png', 'webp'].includes(metadata.format || '') || (metadata.pages || 1) !== 1) return null;
    return await image.rotate().resize({width, height: width, fit: 'inside', withoutEnlargement: true})
      .webp({quality: 75, effort: 2}).timeout({seconds: 3}).toBuffer();
  } catch {
    // Preserve existing authorized image behavior for malformed, large or unsupported inputs.
    return null;
  } finally {
    active = false;
  }
}
