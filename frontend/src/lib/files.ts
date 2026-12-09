/** Must match MAX_UPLOAD_MB in the backend settings. */
export const MAX_UPLOAD_MB = 50

/** Size of the library shown by the storage meter in the sidebar. */
export const LIBRARY_LIMIT_MB = 20
export const LIBRARY_LIMIT_BYTES = LIBRARY_LIMIT_MB * 1024 * 1024

/** Friendly early check. The backend validates the real file content again. */
export function checkPdf(file: File): string | null {
  const looksLikePdf = file.name.toLowerCase().endsWith('.pdf')
  if (!looksLikePdf) return `"${file.name}" is not a PDF. Only PDF files are supported.`
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `"${file.name}" is larger than ${MAX_UPLOAD_MB} MB.`
  }
  if (file.size === 0) return `"${file.name}" is empty.`
  return null
}

/** True on macOS and iOS, where the shortcut modifier is ⌘ rather than Ctrl. */
export function isApplePlatform(): boolean {
  return typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.userAgent)
}
