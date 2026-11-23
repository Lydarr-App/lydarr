interface ToggleProps {
    on: boolean;
    onToggle?: () => void;
    disabled?: boolean;
    label?: string;
    title?: string;
}
export function Toggle({ on, onToggle, disabled = false, label, title }: ToggleProps) {
    const className = `toggle${on ? ' is-on' : ''}${disabled ? ' is-locked' : ''}`;
    if (!onToggle) {
        return (<span className={className} title={title} aria-hidden="true">
        <span className="toggle-knob"/>
      </span>);
    }
    return (<button type="button" className={className} role="switch" aria-checked={on} aria-label={label} title={title} disabled={disabled} onClick={onToggle}>
      <span className="toggle-knob"/>
    </button>);
}
