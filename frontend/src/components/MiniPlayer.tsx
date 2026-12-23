import { useEffect, useRef, useState } from 'react';
import { apiUrl } from '../api/client';
import { gainOf, HEADROOMS, setHeadroom, useHeadroom, type Headroom } from '../hooks/useHeadroom';
import { usePlayableCopy, type PlayableCopy } from '../hooks/usePlayableCopy';
import { clock, playingClock } from './marcas';
import { countOf } from '../services/cifras';
const NO_SE_PUEDE = "Can't play this file in the browser.";
const RECHAZOS_SIN_FORMATO = new Set(['AbortError', 'NotAllowedError']);
function espera(segundos: number): string {
    return segundos < 90 ? `About ${Math.ceil(segundos)} s.` : `About ${Math.round(segundos / 60)} min.`;
}
function Transcoding({ copy }: {
    copy: Extract<PlayableCopy, {
        phase: 'preparing';
    }>;
}) {
    const cola = copy.ahead
        ? `Waiting for ${countOf(copy.ahead, 'other file')} to convert first. `
        : '';
    const cuanto = copy.etaS ? espera(copy.etaS) : 'This takes a few seconds, longer for long tracks.';
    return (<div className="mini-player-notice" role="status">
      <span className="mini-player-transcoding mono">
        TRANSCODING · {copy.source} → {copy.target}
      </span>
      <span className="mini-player-notice-text">
        {cola}Your browser can't play this format, so Lydarr is converting it. {cuanto} The copy
        is temporary: leave this screen and it's deleted, so coming back converts it again.
      </span>
    </div>);
}
function Transcoded({ copy }: {
    copy: Extract<PlayableCopy, {
        phase: 'ready';
    }>;
}) {
    return (<div className="mini-player-notice">
      <span className="mini-player-transcoded mono">
        TRANSCODED · {copy.source} → {copy.target}
      </span>
      <span className="mini-player-notice-text">
        Playing a temporary {copy.target} copy; the original file is unchanged.
      </span>
    </div>);
}
export function MiniPlayer({ fileId, duration, onTime, }: {
    fileId: number;
    duration?: number | null;
    onTime?: (seconds: number | null) => void;
}) {
    const audio = useRef<HTMLAudioElement>(null);
    const [playing, setPlaying] = useState(false);
    const [current, setCurrent] = useState(0);
    const [length, setLength] = useState<number | null>(duration ?? null);
    const [failed, setFailed] = useState(false);
    const [volume, setVolume] = useState(1);
    const headroom = useHeadroom();
    const { copy, prepare, stillHeld } = usePlayableCopy(fileId);
    const repedida = useRef(false);
    const tocarAlCambiar = useRef(false);
    useEffect(() => {
        if (audio.current)
            audio.current.volume = volume * gainOf(headroom);
    }, [volume, headroom]);
    const avisar = useRef(onTime);
    avisar.current = onTime;
    useEffect(() => () => avisar.current?.(null), []);
    function moved(seconds: number) {
        setCurrent(seconds);
        avisar.current?.(seconds);
    }
    async function tocar() {
        const el = audio.current;
        if (!el)
            return;
        try {
            await el.play();
        }
        catch (error) {
            if (error instanceof DOMException && RECHAZOS_SIN_FORMATO.has(error.name))
                return;
            await noSuena();
        }
    }
    async function noSuena() {
        if (copy.phase !== 'ready') {
            if ((await prepare(true)) === 'ready')
                tocarAlCambiar.current = true;
            return;
        }
        if (repedida.current) {
            setFailed(true);
            return;
        }
        const viva = await stillHeld();
        if (repedida.current)
            return;
        if (viva) {
            setFailed(true);
            return;
        }
        repedida.current = true;
        if ((await prepare(true)) === 'ready')
            tocarAlCambiar.current = true;
    }
    const conCopia = copy.phase === 'ready';
    useEffect(() => {
        const el = audio.current;
        if (!conCopia || !el || !tocarAlCambiar.current)
            return;
        tocarAlCambiar.current = false;
        el.load();
        el.currentTime = current;
        void tocar();
    }, [copy]);
    async function toggle() {
        const el = audio.current;
        if (!el)
            return;
        if (!el.paused) {
            el.pause();
            return;
        }
        repedida.current = false;
        if (copy.phase === 'idle') {
            const resultado = await prepare();
            if (resultado === 'ready')
                tocarAlCambiar.current = true;
            if (resultado !== 'direct')
                return;
        }
        await tocar();
    }
    function seek(seconds: number) {
        const el = audio.current;
        if (!el)
            return;
        el.currentTime = seconds;
        moved(seconds);
    }
    const fallo = failed ? NO_SE_PUEDE : copy.phase === 'failed' ? copy.message : null;
    return (<div className="mini-player">
      <audio ref={audio} preload="none" src={apiUrl(`/api/v1/audio/${fileId}${conCopia ? '?copy=1' : ''}`)} onPlay={(event) => {
            const propio = event.currentTarget;
            document.querySelectorAll('audio').forEach((otro) => otro !== propio && otro.pause());
            setPlaying(true);
        }} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} onTimeUpdate={(event) => moved(event.currentTarget.currentTime)} onLoadedMetadata={(event) => {
            const leida = event.currentTarget.duration;
            if (Number.isFinite(leida))
                setLength(leida);
        }} onError={() => void noSuena()}/>
      {fallo ? (<span className="mini-player-note mono">{fallo}</span>) : (<>
          
          <span className="mini-player-time mono">
            {playingClock(current)} / {clock(length)}
          </span>
          <button type="button" className="btn mini-player-toggle" onClick={toggle} disabled={copy.phase === 'preparing'} aria-label={playing ? 'Pause' : 'Play'} title={playing ? 'Pause' : 'Play'}>
            {playing ? '❚❚' : '▶'}
          </button>
          <input type="range" className="mini-player-bar" aria-label="Position" min={0} max={length ?? 0} step={0.1} value={Math.min(current, length ?? current)} disabled={!length} onChange={(event) => seek(Number(event.currentTarget.value))}/>
          <input type="range" className="mini-player-volume" aria-label="Volume" title={`Volume ${Math.round(volume * 100)} %`} min={0} max={1} step={0.05} value={volume} onChange={(event) => setVolume(Number(event.currentTarget.value))}/>
          <select className="mini-player-headroom mono" aria-label="Headroom" title="Plays this many dB below the volume, for loud masters that clip on some equipment. Kept in this browser." value={headroom} onChange={(event) => setHeadroom(Number(event.currentTarget.value) as Headroom)}>
            {HEADROOMS.map((valor) => (<option key={valor} value={valor}>
                {valor === 0 ? '0 dB' : `−${-valor} dB`}
              </option>))}
          </select>
          {copy.phase === 'preparing' && <Transcoding copy={copy}/>}
          {copy.phase === 'ready' && <Transcoded copy={copy}/>}
        </>)}
    </div>);
}
