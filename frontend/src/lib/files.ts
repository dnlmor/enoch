/** Must match MAX_UPLOAD_MB in the backend settings. */
export const MAX_UPLOAD_MB = 50

/** Total size of all stored files. Must match MAX_LIBRARY_MB in the backend settings. */
export const LIBRARY_LIMIT_MB = 50
export const LIBRARY_LIMIT_BYTES = LIBRARY_LIMIT_MB * 1024 * 1024

/** File types Enoch reads: PDF, and PowerPoint .pptx (Milestone 9a). */
export const ACCEPTED_FILES =
  'application/pdf,.pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation,.pptx'

/** Friendly early check. The backend validates the real file content again. */
export function checkFile(file: File): string | null {
  const name = file.name.toLowerCase()
  if (name.endsWith('.ppt')) {
    return `"${file.name}" is an old PowerPoint file. Save it as .pptx and upload that.`
  }
  if (!name.endsWith('.pdf') && !name.endsWith('.pptx')) {
    return `"${file.name}" is not a PDF or PowerPoint file. Only .pdf and .pptx are supported.`
  }
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `"${file.name}" is larger than ${MAX_UPLOAD_MB} MB.`
  }
  if (file.size === 0) return `"${file.name}" is empty.`
  return null
}

/**
 * Friendly early check against the library limit. The backend enforces it.
 * Returns an error message, or null if the file fits.
 */
export function checkLibrarySpace(file: File, usedBytes: number): string | null {
  if (usedBytes + file.size <= LIBRARY_LIMIT_BYTES) return null
  const mb = (bytes: number) => (bytes / 1024 / 1024).toFixed(1)
  return `"${file.name}" (${mb(file.size)} MB) does not fit: ${mb(usedBytes)} MB of ${LIBRARY_LIMIT_MB} MB is used. Delete a document to make room.`
}

/** True on macOS and iOS, where the shortcut modifier is ⌘ rather than Ctrl. */
export function isApplePlatform(): boolean {
  return typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.userAgent)
}
