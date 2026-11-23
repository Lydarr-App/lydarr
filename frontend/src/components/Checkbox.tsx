export function Checkbox({ checked, partial, onChange, label, }: {
    checked: boolean;
    partial?: boolean;
    onChange: (shiftKey: boolean) => void;
    label: string;
}) {
    return (<button type="button" role="checkbox" aria-checked={partial ? 'mixed' : checked} aria-label={label} className={`cbox${checked ? ' is-on' : ''}${partial ? ' is-partial' : ''}`} onClick={(event) => {
            event.stopPropagation();
            onChange(event.shiftKey);
        }}>
      {partial ? '–' : checked ? '✓' : ''}
    </button>);
}
