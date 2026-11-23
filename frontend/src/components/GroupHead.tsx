export function GroupHead({ columns, label, count, open, onToggle, }: {
    columns: number;
    label: string;
    count: string;
    open: boolean;
    onToggle: () => void;
}) {
    return (<tr className={`disc-head${open ? ' is-open' : ''}`}>
      <td colSpan={columns}>
        <button type="button" className="disc-toggle" onClick={onToggle} aria-expanded={open}>
          <span className="disc-caret mono" aria-hidden="true">
            {open ? '▾' : '▸'}
          </span>
          <span className="disc-label mono">{label}</span>
          <span className="disc-count mono">{count}</span>
        </button>
      </td>
    </tr>);
}
