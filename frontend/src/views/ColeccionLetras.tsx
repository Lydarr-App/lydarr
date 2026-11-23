import { api } from '../api/client';
import { LyricBar, spreadParts } from '../components/LyricBar';
import { useAction } from '../hooks/useAction';
import type { CollectionFile, LyricBreakdown } from './coleccionTipos';
import { lyricBucket } from './coleccionTipos';
const LABELS: Record<string, string> = {
    synced: 'Synced',
    plain: 'Plain',
    instrumental: 'Instrumental',
    'no lyrics': 'No lyric',
};
const NUMBER_COLORS: Record<string, string> = {
    synced: 'var(--ac-text)',
    plain: 'var(--plain-text)',
    instrumental: 'var(--inst-text)',
    'no lyrics': 'var(--warn)',
};
export function LyricsPanel({ node, lyrics, files, onDone, }: {
    node: string;
    lyrics: LyricBreakdown;
    files: CollectionFile[];
    onDone: () => void;
}) {
    const { run, busy, failure } = useAction();
    const total = lyrics.synced + lyrics.plain + lyrics.instrumental + lyrics.none;
    const reparto = { files_total: total, ...lyrics };
    const tramos = spreadParts(reparto);
    const resolubles = files
        .filter((file) => lyricBucket(file.lyric.state) === 'none')
        .map((file) => file.id);
    async function resolver() {
        await run(async () => {
            await api.post('/api/v1/files/search-lyrics', { ids: resolubles });
            onDone();
        }, 'lyrics');
    }
    return (<div className="mc-detail-block">
      <div className="mc-block mono">
        LYRICS IN {node === 'review' ? 'REVIEW' : 'THIS FOLDER'}
      </div>

      
      <LyricBar data={reparto} className="mc-lyric-bar"/>

      <div className="mc-split-legend">
        {tramos.map(([key, cuantos, color]) => (<div key={key} className="mc-split-row">
            <span className="mc-split-dot" style={{ background: color }}/>
            <span className="mc-split-label">{LABELS[key]}</span>
            <span className="mc-split-n mono" style={{ color: NUMBER_COLORS[key] }}>
              {cuantos}
            </span>
          </div>))}
      </div>

      {lyrics.instrumental > 0 && (<p className="mc-note is-instrumental mono">
          An instrumental has no words to find, so it is not counted as missing — and
          there is no .lrc to open.
        </p>)}

      {failure && <p className="mc-selbar-fail mono">{failure}</p>}

      
      {node === 'review' ? (<p className="mc-note mono">
          move them into your collection first — files in Lidarr's folders that Lidarr
          doesn't know never get lyrics
        </p>) : (<>
          <div className="mc-detail-actions">
            <button className="btn mc-split-action" disabled={busy || resolubles.length === 0} onClick={resolver}>
              {busy
                ? 'Working…'
                : lyrics.none === 0
                    ? 'Nothing to resolve'
                    : resolubles.length === lyrics.none
                        ? `Resolve the ${lyrics.none} missing`
                        : `Resolve ${resolubles.length} of the ${lyrics.none} missing`}
            </button>
          </div>

          <p className="mc-note mono">
            resolving before or after a move gives the same result — the audio hash
            survives the move, and the lyric follows the file
          </p>
        </>)}
    </div>);
}
