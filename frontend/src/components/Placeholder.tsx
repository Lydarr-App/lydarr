import type { Query } from '../api/hooks';
import { ErrorPanel } from './ErrorPanel';
export function Placeholder<T>({ query, empty, }: {
    query: Query<T>;
    empty: string;
}) {
    if (query.error) {
        return (<ErrorPanel error={query.error.message} title="Could not load this view." onRetry={query.reload}/>);
    }
    if (query.loading) {
        return <div className="placeholder mono">Loading…</div>;
    }
    return empty ? <div className="placeholder">{empty}</div> : null;
}
