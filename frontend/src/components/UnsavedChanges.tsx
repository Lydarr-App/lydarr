import { useRef } from 'react';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
export function UnsavedChanges({ saving, onStay, onDiscard, onSave, }: {
    saving: boolean;
    onStay: () => void;
    onDiscard: () => void;
    onSave: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onStay);
    return (<div className="veil" onClick={onStay}>
      <div ref={caja} className="modal modal-narrow" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <span className="label">Unsaved changes</span>
        </div>
        <p className="modal-text">
          You changed some settings on this page and have not saved them. Leaving now would
          discard them.
        </p>
        <div className="modal-foot">
          <button className="btn" onClick={onStay}>
            Stay here
          </button>
          <button className="btn" onClick={onDiscard}>
            Discard changes
          </button>
          <button className="btn btn-primary" onClick={onSave} disabled={saving}>
            {saving ? 'Saving…' : 'Save and continue'}
          </button>
        </div>
      </div>
    </div>);
}
