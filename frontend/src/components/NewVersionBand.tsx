import { useEffect } from 'react';
import { hasUnsavedChanges } from '../hooks/useUnsavedGuard';
import { UI_VERSION } from '../version';
const RECARGADA_PARA = 'lydarr.reloadedFor';
export function NewVersionBand({ serverVersion }: {
    serverVersion: string | undefined;
}) {
    const distinta = Boolean(serverVersion && UI_VERSION && serverVersion !== UI_VERSION);
    useEffect(() => {
        if (!distinta || !serverVersion || hasUnsavedChanges())
            return;
        if (sessionStorage.getItem(RECARGADA_PARA) === serverVersion)
            return;
        sessionStorage.setItem(RECARGADA_PARA, serverVersion);
        window.location.reload();
    });
    if (!distinta)
        return null;
    return (<div className="band band-warn" role="alert">
      <span className="band-dot is-warn" aria-hidden="true"/>
      <div className="band-body">
        <div className="band-title">Lydarr was updated to {serverVersion}</div>
        <p className="band-text">
          This page is still running {UI_VERSION}. Reload it to use the new version; if
          you have unsaved changes, save them first.
        </p>
      </div>
      <button className="btn btn-primary" onClick={() => window.location.reload()}>
        Reload
      </button>
    </div>);
}
