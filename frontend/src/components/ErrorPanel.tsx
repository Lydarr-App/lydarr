export function ErrorPanel({ error, title, onRetry, }: {
    error: string | null | undefined;
    title?: string;
    onRetry?: () => void;
}) {
    if (!error && !title)
        return null;
    if (!title) {
        return <div className="error-panel">{error}</div>;
    }
    return (<div className="error-panel">
      <strong>{title}</strong>
      
      <div className="error-detail mono">{error}</div>
      {onRetry && (<button className="btn error-retry" onClick={onRetry}>
          Retry
        </button>)}
    </div>);
}
