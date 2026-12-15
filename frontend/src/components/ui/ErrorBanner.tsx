interface ErrorBannerProps {
  title: string
  message: string
  onRetry?: () => void
  onDismiss?: () => void
  /** The request's ID in the server logs, shown so a problem can be traced. */
  reference?: string
}

export function ErrorBanner({ title, message, onRetry, onDismiss, reference }: ErrorBannerProps) {
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50/60 px-3 py-2.5">
      <p className="font-medium text-red-900">{title}</p>
      <p className="mt-0.5 text-[13px] text-red-800">{message}</p>
      {reference && (
        <p className="mt-1 text-xs text-red-700/80">
          Reference: <span className="font-mono select-all">{reference}</span>
        </p>
      )}
      {(onRetry || onDismiss) && (
        <div className="mt-2 flex gap-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="h-7 rounded-md border border-red-200 bg-white px-2.5 text-xs font-medium text-red-900 hover:bg-red-50"
            >
              Try again
            </button>
          )}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="h-7 rounded-md px-2.5 text-xs text-red-800 hover:bg-red-100"
            >
              Dismiss
            </button>
          )}
        </div>
      )}
    </div>
  )
}
