import { LIBRARY_LIMIT_BYTES, LIBRARY_LIMIT_MB } from '../../lib/files'
import { formatBytes } from '../../lib/format'
import type { DocumentInfo } from '../../types/api'

/** How much of the library (50 MB) is used, summed from every stored file. */
export function StorageMeter({ documents }: { documents: DocumentInfo[] }) {
  const used = documents.reduce((sum, d) => sum + d.size_bytes, 0)
  const ratio = Math.min(used / LIBRARY_LIMIT_BYTES, 1)
  const percent = Math.round(ratio * 100)
  const tone = ratio >= 1 ? 'bg-red-500' : ratio >= 0.8 ? 'bg-amber-500' : 'bg-accent'

  return (
    <div className="border-t border-zinc-200 px-3 py-3">
      <div className="mb-1.5 flex items-baseline justify-between text-xs">
        <span id="storage-label" className="font-medium text-zinc-700">
          Storage
        </span>
        <span className="text-zinc-500 tabular-nums">
          {formatBytes(used)} of {LIBRARY_LIMIT_MB} MB
        </span>
      </div>
      <div
        role="meter"
        aria-labelledby="storage-label"
        aria-valuemin={0}
        aria-valuemax={LIBRARY_LIMIT_BYTES}
        aria-valuenow={Math.min(used, LIBRARY_LIMIT_BYTES)}
        aria-valuetext={`${formatBytes(used)} of ${LIBRARY_LIMIT_MB} MB used`}
        className="h-1.5 overflow-hidden rounded-full bg-zinc-200"
      >
        <div
          className={`h-full rounded-full transition-[width] duration-500 ${tone}`}
          style={{ width: `${used > 0 ? Math.max(percent, 2) : 0}%` }}
        />
      </div>
      {ratio >= 1 && (
        <p className="mt-1.5 text-xs text-red-700">
          Library is full. Delete a document to make room.
        </p>
      )}
    </div>
  )
}
