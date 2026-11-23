import { formatCount } from '../services/cifras';
const f = (n: number) => formatCount(n);
export function Pager({ offset, limit, total, onOffset, previous = 'Previous', next = 'Next', }: {
    offset: number;
    limit: number;
    total: number;
    onOffset: (offset: number) => void;
    previous?: string;
    next?: string;
}) {
    if (limit <= 0 || total <= limit)
        return null;
    return (<div className="pager">
      <button className="btn" disabled={offset === 0} onClick={() => onOffset(Math.max(0, offset - limit))}>
        {previous}
      </button>
      <span className="mono pager-position">
        {f(offset + 1)}–{f(Math.min(offset + limit, total))} of {f(total)}
      </span>
      <button className="btn" disabled={offset + limit >= total} onClick={() => onOffset(offset + limit)}>
        {next}
      </button>
    </div>);
}
