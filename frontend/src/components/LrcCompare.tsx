import { useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { errorText, useAction } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
import { type Comparison, type Decision, type Line, type Row, align, extensionDe } from './compararLrc';
import { clock, stamp } from './marcas';
import { goesAway } from './papelera';
import { enTabla } from '../services/tabla';
import { REASON_TAGS } from './motivosLrc';
const OUTCOMES: Record<Decision, string> = {
    keep_file: 'Keep the file’s',
    use_lydarr: 'Use Lydarr’s',
    discard_and_search: 'Discard and search again',
};
function dudaDe(bajada: NonNullable<Comparison['downgrade']>): string {
    if (bajada.gap_s !== null && bajada.gap_s !== 0)
        return ` Its timing is ${Math.abs(bajada.gap_s).toFixed(1)} s ${bajada.gap_s > 0 ? 'longer' : 'shorter'} than this file.`;
    if (bajada.version_doubt)
        return ' It may be another version of the song.';
    return '';
}
function consequence(decision: Decision, data: Comparison, papelera: boolean): string {
    const tuya = data.lydarr?.source === 'manual' || data.lydarr?.source === 'manual_external';
    if (decision === 'keep_file' && data.downgrade) {
        const b = data.downgrade;
        const por = b.to === 'plain' ? 'a plain one' : 'no lyric';
        const otros = b.shared_with;
        const copias = otros > 0 ? `, also for the ${otros} other ${otros === 1 ? 'file' : 'files'} that share it` : '';
        return `This replaces a ${b.from} lyric with ${por}${copias}.${dudaDe(b)}`;
    }
    if (decision === 'keep_file') {
        if (data.timing_only)
            return 'Keeps it as it is: players may show the lines at the wrong time.';
        const otros = data.lydarr?.shared_with ?? 0;
        const perdida = tuya && !papelera
            ? ' The lyric you edited in Lydarr is lost for good: the recycle bin is off.'
            : '';
        return otros > 0
            ? `Its ${extensionDe(data)} becomes the lyric of this song — also for the ${otros} other ${otros === 1 ? 'file' : 'files'} that share it.${perdida}`
            : `Its ${extensionDe(data)} stays, and becomes the lyric of this song.${perdida}`;
    }
    const lrc = `The ${extensionDe(data)} ${goesAway(papelera)}`;
    if (decision === 'use_lydarr')
        return `${lrc}, and Lydarr’s lyric is written in its place.`;
    if (data.accepted)
        return `${lrc}, and Lydarr searches LRCLIB now, undoing your acceptance. If nothing turns up, the lyric you kept stays.`;
    if (tuya)
        return `${lrc}, and your own lyric is written back. Lydarr does not search over a lyric you edited.`;
    return `${lrc}, and Lydarr searches LRCLIB now. If nothing turns up, it retries weekly.`;
}
function etiqueta(decision: Decision, data: Comparison): string {
    if (decision === 'keep_file' && data.downgrade)
        return data.downgrade.to === 'plain' ? 'Replace with plain' : 'Replace with no lyric';
    return OUTCOMES[decision];
}
function problemText(line: Line, previas: Line[], duracion: number | null): string | null {
    if (line.problem === 'out_of_order' && line.t !== null) {
        const mayor = Math.max(...previas.filter((l) => l.text.trim()).map((l) => l.t ?? -Infinity));
        return Number.isFinite(mayor)
            ? `out of order: ${stamp(line.t)} before ${stamp(mayor)}`
            : 'out of order';
    }
    if (line.problem === 'past_the_end')
        return `past the end of the audio (${clock(duracion)})`;
    return null;
}
const SAME_TIME_S = 0.5;
export function LrcCompare({ fileId, onClose, onDecided, }: {
    fileId: number;
    onClose: () => void;
    onDecided: (decision: Decision, respuesta: Record<string, unknown>) => void;
}) {
    const papelera = useRecycleBin();
    const [data, setData] = useState<Comparison | null>(null);
    const [loadFailure, setLoadFailure] = useState<string | null>(null);
    const [pending, setPending] = useState<Decision | null>(null);
    const { run, busy, failure } = useAction<Record<string, unknown>>();
    const caja = useRef<HTMLDivElement>(null);
    useEffect(() => {
        let alive = true;
        api
            .get<Comparison>(`/api/v1/files/${fileId}/lrc-compare`)
            .then((r) => alive && setData(r))
            .catch((error) => alive && setLoadFailure(errorText(error)));
        return () => {
            alive = false;
        };
    }, [fileId]);
    useEscape(onClose);
    useFocusTrap(caja);
    async function decide(decision: Decision) {
        setPending(decision);
        const respuesta = await run(async () => ((await api.post(`/api/v1/files/${fileId}/lrc-decision`, {
            decision,
            ...(decision === 'keep_file' && data?.downgrade ? { confirm_downgrade: true } : {}),
        })) ??
            {}) as Record<string, unknown>, 'decide');
        setPending(null);
        if (respuesta !== undefined)
            onDecided(decision, respuesta);
    }
    const conLydarr = data?.lydarr != null;
    const filas: Row[] = !data
        ? []
        : conLydarr
            ? align(data.lrc_lines, data.lydarr_lines)
            : data.lrc_lines.map((l) => ({ lrc: l, lydarr: null }));
    return (<div className="veil" onClick={onClose}>
      <div ref={caja} tabIndex={-1} role="dialog" aria-label="Compare lyrics" className={`modal modal-compare${conLydarr ? '' : ' is-two'}`} onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <strong>Compare lyrics</strong>
          {(data?.reasons ?? []).map((r) => (<span key={r} className={`cmp-reason mono${data?.noted?.includes(r) ? ' is-noted' : ''}`} title={data?.noted?.includes(r) ? 'Noted: this alone does not make the lyric invalid' : undefined}>
              {enTabla(REASON_TAGS, r) ?? 'failed a check'}
            </span>))}
        </div>
        {data && <span className="modal-path mono">{data.file.path}</span>}

        <div className="cmp-body">
          {loadFailure && <div className="note note-warn">{loadFailure}</div>}
          {!data && !loadFailure && <div className="placeholder">Reading the file…</div>}

          {data && !conLydarr && (<div className="note note-warn">
              Lydarr has no lyric for this track. There is nothing to compare against: only the
              file’s own .lrc. Keep it, or discard it so Lydarr searches for one.
            </div>)}
          {data?.timing_only && (<div className="note note-warn">
              The problem is the <strong>timing</strong>, not the words: the lyric may be right
              and its timestamps wrong. The marked line is the one that fails.
            </div>)}

          {data && (<>
              <div className="cmp-grid cmp-data">
                <span />
                <span className="lbl">Audio tags</span>
                <span className="lbl">{extensionDe(data)} on disk</span>
                {conLydarr && <span className="lbl">Lydarr’s lyric</span>}
                <DataRow label="Artist" tags={data.tags.artist} lrc={data.lrc.artist} lydarr={data.lydarr?.artist} off={data.mismatch.artist} conLydarr={conLydarr}/>
                <DataRow label="Title" tags={data.tags.title} lrc={data.lrc.title} lydarr={data.lydarr?.title} off={data.mismatch.title} conLydarr={conLydarr}/>
                <DataRow label="Album" tags={data.tags.album} lrc={data.lrc.album} lydarr={data.lydarr?.album} off={false} conLydarr={conLydarr}/>
                
                <DataRow label="Duration" tags={clock(data.tags.duration)} lrc={data.lrc.duration === null ? null : `last line ${clock(data.lrc.duration)}`} lydarr={data.lydarr ? clock(data.lydarr.duration) : null} off={data.mismatch.duration} conLydarr={conLydarr}/>
                <DataRow label="Lines" tags="—" lrc={`${data.lrc.lines} · ${data.lrc.synced ? 'synced' : 'plain'}`} lydarr={data.lydarr
                ? `${data.lydarr.lines} · ${data.lydarr.synced ? 'synced' : 'plain'}`
                : null} off={false} conLydarr={conLydarr}/>
              </div>

              <div className="section-head cmp-lines-head">
                <span className="section-title">The lyric, line by line</span>
              </div>
              <div className="cmp-lines mono">
                
                <div className="cmp-line cmp-cols">
                  <span className="lbl">{extensionDe(data)} on disk</span>
                  {conLydarr && <span className="lbl">Lydarr’s lyric</span>}
                </div>
                {filas.map((fila, n) => {
                const previas = fila.lrc
                    ? data.lrc_lines.slice(0, data.lrc_lines.indexOf(fila.lrc))
                    : [];
                const culpa = fila.lrc
                    ? problemText(fila.lrc, previas, data.tags.duration)
                    : null;
                const otroTiempo = fila.lrc?.t != null &&
                    fila.lydarr?.t != null &&
                    Math.abs(fila.lrc.t - fila.lydarr.t) >= SAME_TIME_S;
                return (<div className="cmp-line" key={n}>
                      <LineCell line={fila.lrc} bad={culpa}/>
                      {conLydarr && <LineCell line={fila.lydarr} bad={null}/>}
                      {otroTiempo && (<span className="cmp-note">
                          .lrc at {stamp(fila.lrc!.t!)} · Lydarr at {stamp(fila.lydarr!.t!)}
                        </span>)}
                    </div>);
            })}
              </div>
            </>)}
        </div>

        <div className="modal-foot cmp-foot">
          {failure && <span className="cmp-failure">{failure}</span>}
          {data?.decisions.map((d) => (<div className="cmp-out" key={d}>
              <button className="btn" disabled={busy} onClick={() => decide(d)}>
                {pending === d ? '…' : etiqueta(d, data)}
              </button>
              <span className="modal-note">{consequence(d, data, papelera)}</span>
            </div>))}
          <button className="btn cmp-close" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>);
}
function DataRow({ label, tags, lrc, lydarr, off, conLydarr, }: {
    label: string;
    tags: string | null;
    lrc: string | null;
    lydarr: string | null | undefined;
    off: boolean;
    conLydarr: boolean;
}) {
    return (<>
      <span className="lbl">{label}</span>
      <span className="mono">{tags ?? '—'}</span>
      <span className={`mono${off ? ' is-off' : ''}`} title={off ? 'Does not match the audio tags' : undefined}>
        {lrc ?? '—'}
      </span>
      {conLydarr && <span className="mono">{lydarr ?? '—'}</span>}
    </>);
}
function LineCell({ line, bad }: {
    line: Line | null;
    bad: string | null;
}) {
    if (!line)
        return <span className="cmp-cell is-missing">—</span>;
    return (<span className={`cmp-cell${bad ? ' is-off' : ''}`}>
      <span className="cmp-t">{line.t === null ? '' : stamp(line.t)}</span>
      
      <span>{line.text || '♪'}</span>
      {bad && <span className="cmp-why">{bad}</span>}
    </span>);
}
