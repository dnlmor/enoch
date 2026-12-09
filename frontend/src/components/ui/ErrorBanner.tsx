interface ErrorBannerProps {
  title: string
  message: string
  onRetry?: () => void
  onDismiss?: () => void
}

export function ErrorBanner({ title, message, onRetry, onDismiss }: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900"
    >
      <p className="font-medium">{title}</p>
      <p className="mt-0.5 text-red-800">{message}</p>
      {(onRetry || onDismiss) && (
        <div className="mt-2 flex gap-3">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="font-medium underline underline-offset-2"
            >
              Try again
            </button>
          )}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="text-red-800 underline underline-offset-2"
            >
              Dismiss
            </button>
          )}
        </div>
      )}
    </div>
  )
}
