export function HiddenTag({ label = 'hidden' }: {
    label?: string;
}) {
    return (<span className="task-internal mono" title="Hidden from the user. Visible because SHOW_HIDDEN is set.">
      {label}
    </span>);
}
