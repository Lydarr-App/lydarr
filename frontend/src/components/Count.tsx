import { formatCount } from '../services/cifras';
export function Count({ label, value, note }: {
    label: string;
    value: number;
    note?: string;
}) {
    return (<div className="migration-count">
      <dt>
        {label}
        {note && <span className="migration-count-note">{note}</span>}
      </dt>
      <dd className="mono">{formatCount(value)}</dd>
    </div>);
}
