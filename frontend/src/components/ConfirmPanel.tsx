interface Props {
    warning: string;
    confirmLabel: string;
    onCancel: () => void;
    onConfirm: () => void;
}
export function ConfirmPanel({ warning, confirmLabel, onCancel, onConfirm }: Props) {
    return (<div className="confirm-panel">
      <span className="mono">{warning}</span>
      <button className="btn" onClick={onCancel}>
        Cancel
      </button>
      <button className="btn btn-danger" onClick={onConfirm}>
        {confirmLabel}
      </button>
    </div>);
}
