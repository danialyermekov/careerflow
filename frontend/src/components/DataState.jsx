export function EmptyState({ message, actionLabel, onAction, actionHref, className = '' }) {
  return (
    <div className={`publicEmpty ${className}`.trim()}>
      <p>{message}</p>
      {actionLabel && (actionHref
        ? <a href={actionHref} className="v3SecondaryLink">{actionLabel}</a>
        : <button type="button" onClick={onAction}>{actionLabel}</button>)}
    </div>
  )
}

export function ErrorState({ message, retryLabel, onRetry, className = '' }) {
  return (
    <div className={`v3ErrorState ${className}`.trim()} role="alert">
      <p>{message}</p>
      {onRetry && <button type="button" onClick={onRetry}>{retryLabel}</button>}
    </div>
  )
}
