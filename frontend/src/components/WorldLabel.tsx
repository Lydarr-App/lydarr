export function WorldLabel({ label, color }: {
    label: string;
    color: string;
}) {
    return (<span className="pan-headline-label world-label">
      <span className="pan-swatch" style={{ background: color }}/>
      {label}
    </span>);
}
