import { useEffect, useState, useRef } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import { useAction } from '../hooks/useAction';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
interface TagRow {
    key: string;
    value?: string;
    cut?: boolean;
    lyrics?: boolean;
    chars?: number;
}
interface TagList {
    tags: TagRow[];
    total: number;
    truncated: boolean;
}
export function Cover({ fileKey, big }: {
    fileKey: number;
    big?: boolean;
}) {
    const [roto, setRoto] = useState(false);
    useEffect(() => setRoto(false), [fileKey]);
    if (roto)
        return null;
    return (<img className={big ? 'tag-cover is-big' : 'tag-cover'} src={`/api/v1/images/embedded/${fileKey}`} width={big ? 160 : 32} height={big ? 160 : 32} alt="" onError={() => setRoto(true)}/>);
}
const TAG_GROUPS: {
    title: string;
    keys: string[];
}[] = [
    {
        title: 'Track',
        keys: [
            'title', 'artist', 'performer', 'composer',
            'track', 'tracknumber', 'tracktotal', 'totaltracks',
            'disc', 'discnumber', 'disctotal', 'totaldiscs',
            'isrc', 'bpm', 'length',
        ],
    },
    {
        title: 'Album',
        keys: [
            'album', 'album_artist', 'albumartist', 'media', 'compilation',
            'date', 'originaldate', 'originalyear', 'releasedate',
            'genre', 'label', 'publisher', 'organization',
            'catalognumber', 'labelno', 'barcode',
            'releasecountry', 'releasestatus', 'releasetype',
        ],
    },
    {
        title: 'Audio',
        keys: [
            'replaygain_track_gain', 'replaygain_track_peak',
            'replaygain_album_gain', 'replaygain_album_peak',
            'encoder', 'encodedby', 'tool name', 'tool version', 'cdtoc',
        ],
    },
    {
        title: 'MusicBrainz',
        keys: [
            'musicbrainz_artistid', 'musicbrainz_albumartistid',
            'musicbrainz_albumid', 'musicbrainz_releasegroupid',
            'musicbrainz_trackid', 'musicbrainz_releasetrackid',
            'musicbrainz_albumstatus', 'musicbrainz_albumtype',
        ],
    },
];
const TAG_GROUP_LAST = { title: 'AcoustID', keys: ['acoustid_id', 'acoustid_fingerprint'] };
const LARGO_LEGIBLE = 120;
function agrupar(tags: TagRow[]): {
    title: string;
    rows: TagRow[];
}[] {
    const porClave = new Map(tags.map((t) => [t.key.toLowerCase(), t]));
    const usadas = new Set<string>();
    const salida: {
        title: string;
        rows: TagRow[];
    }[] = [];
    for (const grupo of TAG_GROUPS) {
        const rows: TagRow[] = [];
        for (const clave of grupo.keys) {
            const fila = porClave.get(clave);
            if (fila) {
                rows.push(fila);
                usadas.add(clave);
            }
        }
        if (rows.length)
            salida.push({ title: grupo.title, rows });
    }
    const ultimas: TagRow[] = [];
    for (const clave of TAG_GROUP_LAST.keys) {
        const fila = porClave.get(clave);
        if (fila) {
            ultimas.push(fila);
            usadas.add(clave);
        }
    }
    const resto = tags
        .filter((t) => !usadas.has(t.key.toLowerCase()))
        .sort((a, b) => a.key.localeCompare(b.key));
    if (resto.length)
        salida.push({ title: 'Other', rows: resto });
    if (ultimas.length)
        salida.push({ title: TAG_GROUP_LAST.title, rows: ultimas });
    return salida;
}
export function AllTags({ fileKey }: {
    fileKey: number | null;
}) {
    const datos = useQuery<TagList>(fileKey === null ? null : `/api/v1/files/${fileKey}/tags`);
    if (fileKey === null)
        return <p className="inspector-empty mono">No file to read.</p>;
    if (datos.loading)
        return <p className="inspector-empty mono">Reading the file…</p>;
    if (datos.error || !datos.data)
        return (<p className="inspector-empty mono">
        {datos.error?.message || 'The tags could not be read.'}
      </p>);
    const { tags, total, truncated } = datos.data;
    if (tags.length === 0)
        return <p className="inspector-empty mono">This file carries no tags.</p>;
    return (<div className="inspector-section">
      
      <div className="inspector-section-head mono tag-head">
        <span>Tag name</span>
        <span>Tag value</span>
        <span className="tag-count">
          {total} tag{total === 1 ? '' : 's'} on file
          {truncated && ` · showing ${tags.length}`}
        </span>
      </div>
      {agrupar(tags).map((grupo) => (<div key={grupo.title}>
          
          <div className="tag-group mono">{grupo.title}</div>
          {grupo.rows.map((row) => (<div className="inspector-row tag-row" key={row.key}>
              <span className="inspector-key mono">{row.key}</span>
              <span className={`inspector-value mono${(row.value?.length ?? 0) > LARGO_LEGIBLE ? ' is-blob' : ''}`} title={(row.value?.length ?? 0) > LARGO_LEGIBLE ? row.value : undefined}>
                {row.lyrics
                    ? `embedded lyric, ${row.chars} characters — read it in RAW .LRC`
                    : (row.value?.length ?? 0) > LARGO_LEGIBLE
                        ? `${row.value?.length} characters`
                        : `${row.value || '—'}${row.cut ? ' …' : ''}`}
              </span>
            </div>))}
        </div>))}
    </div>);
}
export function TagsModal({ fileKey, name, tags, editable, onDone, onClose, }: {
    fileKey: number;
    name?: string;
    tags?: {
        artist?: string | null;
        title?: string | null;
    };
    editable?: boolean;
    onDone?: () => void;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onClose);
    return createPortal(<div className="veil" onClick={onClose}>
      <div ref={caja} className="modal mc-tags-modal" role="dialog" aria-modal="true" aria-label="all tags on file" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <span className="mono">{name ?? 'TAGS ON FILE'}</span>
          <button className="btn" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="mc-tags-body">
          
          <div className="mc-tags-aside">
            <Cover fileKey={fileKey} big/>
            
            {editable && (<FixTags key={fileKey} fileKey={fileKey} tags={tags ?? {}} onDone={() => {
                onDone?.();
                onClose();
            }}/>)}
          </div>
          <AllTags fileKey={fileKey}/>
        </div>
      </div>
    </div>, document.body);
}
function FixTags({ fileKey, tags, onDone, }: {
    fileKey: number;
    tags: {
        artist?: string | null;
        title?: string | null;
    };
    onDone: () => void;
}) {
    const [artist, setArtist] = useState(tags.artist ?? '');
    const [title, setTitle] = useState(tags.title ?? '');
    const { run, busy, failure } = useAction();
    async function guardar() {
        await run(async () => {
            await api.post('/api/v1/collection/tags', { id: fileKey, artist, title });
            onDone();
        }, 'tags');
    }
    const listo = artist.trim().length > 0 && title.trim().length > 0;
    return (<div className="mc-tags-fix">
      <input className="mc-filter mono" value={artist} onChange={(event) => setArtist(event.target.value)} placeholder="artist" aria-label="artist tag"/>
      <input className="mc-filter mono" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="title" aria-label="title tag"/>
      <p className="mc-note mono">
        written inside the file — the audio hash does not change, so the lyric stays
        with it
      </p>
      {failure && <p className="mc-selbar-fail mono">{failure}</p>}
      <div className="mc-detail-actions">
        <button className="btn" disabled={busy || !listo} onClick={guardar}>
          {busy ? 'Writing…' : 'Fix tags'}
        </button>
      </div>
    </div>);
}
