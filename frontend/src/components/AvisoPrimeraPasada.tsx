import { useState } from 'react';
import { Modal } from './Modal';
import { explainerPending, explainerSeen } from './primeraPartida';
export function AvisoPrimeraPasada() {
    const abierto = explainerPending();
    const [, repintar] = useState(0);
    const cerrar = () => {
        explainerSeen();
        repintar((n) => n + 1);
    };
    if (!abierto)
        return null;
    return (<Modal onClose={cerrar} className="modal modal-narrow" labelledBy="aviso-primera-pasada">
      <div className="modal-head">
        <span className="label" id="aviso-primera-pasada">
          Lydarr is getting to know your library
        </span>
      </div>
      <div className="modal-text">
        <ol>
          <li>
            <strong>Reading Lidarr’s catalogue</strong>: your artists, albums and tracks.
            Usually a minute or two.
          </li>
          <li>
            <strong>Scanning your files</strong>: Lydarr fingerprints every audio file, so it
            can recognise each one later even if it is moved or renamed. This is the slow
            part: it depends on how big your library is, the formats it holds and whether it
            lives on a network share. A large library can take a while.
          </li>
          <li>
            <strong>Matching the two</strong>, and importing the lyric files already on disk.
          </li>
        </ol>
        <p>You can close this and use Lydarr meanwhile: the band at the top shows the progress.</p>
      </div>
      <div className="modal-foot">
        <button className="btn btn-primary" onClick={cerrar}>
          OK
        </button>
      </div>
    </Modal>);
}
