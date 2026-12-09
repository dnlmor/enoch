export const MAX_UPLOAD_MB = 20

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
