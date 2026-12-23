import { Modal } from './Modal';
export function UnsavedChanges({ saving, onStay, onDiscard, onSave, }: {
    saving: boolean;
    onStay: () => void;
    onDiscard: () => void;
    onSave: () => void;
}) {
    return (<Modal onClose={onStay} className="modal modal-narrow" label="Unsaved changes">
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
    </Modal>);
}
