import { useQuery } from '../api/hooks';
import { useRef } from 'react';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
interface Stats {
    total: number;
    library: number;
    bin_retention_days: number;
    bin_notice_days: number;
    by_artist_folder: {
        name: string;
        on_disk: number;
        cataloged: number;
        extra: number;
    }[];
    by_reason: Record<string, number>;
    known: Record<string, number>;
}
function Bar({ value, total }: {
    value: number;
    total: number;
}) {
    const pct = total > 0 ? Math.round((value / total) * 100) : 0;
    return (<span className="mc-bar">
      <span className="mc-bar-fill" style={{ width: `${pct}%` }}/>
    </span>);
}
function WholePicture({ states, data, }: {
    states: {
        review: number;
        collection: number;
        bin: number;
    };
    data: Stats;
}) {
    const cards: [
        number,
        string,
        string,
        string,
        string
    ][] = [
        [
            states.review,
            'READ ONLY',
            'Needs review',
            'mc-pile-review',
            'Inside a path Lidarr owns. Knowing they exist is all this screen offers.',
        ],
        [
            states.collection,
            'YOURS',
            'In my collection',
            'mc-pile-mine',
            'In a folder you named, outside every root Lidarr monitors.',
        ],
        [
            states.bin,
            'RECOVERABLE',
            'Deleted',
            'mc-pile-bin',
            `In the bin for ${data.bin_retention_days} days, then deleted for good` +
                (data.bin_notice_days < data.bin_retention_days
                    ? ` — after ${data.bin_notice_days} days Lydarr reminds you they are still there.`
                    : '.'),
        ],
    ];
    const suma = states.review + states.collection + states.bin;
    return (<div className="mc-detail-block">
      <div className="mc-block mono">THE WHOLE PICTURE</div>
      
      <p className="mc-note mono">
        {data.library} files on disk · {data.total} of them uncatalogued, which is{' '}
        {data.library > 0 ? ((data.total / data.library) * 100).toFixed(1) : '0.0'}%
      </p>

      <div className="mc-piles">
        {cards.map(([count, who, label, tone, note]) => (<div className={`mc-pile ${tone}`} key={label}>
            <div className="mc-pile-who mono">{who}</div>
            <div className="mc-pile-line">
              <span className="mc-pile-n mono">{count}</span>
              
              <span className="mc-pile-pct mono">
                {suma > 0 ? Math.round((count / suma) * 100) : 0}%
              </span>
            </div>
            <div className="mc-pile-label">{label}</div>
            <div className="mc-pile-note mono">{note}</div>
          </div>))}
      </div>

      
      <p className="mc-note mono">
        Σ {states.review} + {states.collection} + {states.bin} = {suma} files in these
        three piles
      </p>
    </div>);
}
export function DetailsModal({ states, onClose, }: {
    states: {
        review: number;
        collection: number;
        bin: number;
    };
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    const stats = useQuery<Stats>('/api/v1/collection/stats');
    useEscape(onClose);
    const data = stats.data;
    return (<div className="veil" onClick={onClose}>
      <div ref={caja} className="mc-modal quaver" role="dialog" aria-modal="true" aria-labelledby="mc-modal-title" onClick={(event) => event.stopPropagation()}>
        <div className="mc-modal-head">
          <span className="run-title" id="mc-modal-title">
            Collection details
          </span>
          <button className="btn" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        <div className="mc-modal-body">
          {!data ? (<p className="mc-nothing mono">Loading…</p>) : (<>
              <WholePicture states={states} data={data}/>

              <div className="mc-detail-block">
                <div className="mc-block mono">BY ARTIST FOLDER</div>
              
              <p className="mc-note mono">
                these are Lidarr&apos;s artist folders, not your own — they are not
                nodes of the tree and they do not navigate. A folder shows up only
                when what is on disk is more than what Lidarr catalogues.
              </p>
                {data.by_artist_folder.map((folder) => (<div className="mc-stat" key={folder.name}>
                    <span className="mc-stat-name mono">{folder.name}</span>
                    <Bar value={folder.extra} total={folder.on_disk}/>
                    <span className="mc-stat-n mono">
                      {folder.extra} of {folder.on_disk}
                    </span>
                  </div>))}
              </div>

              <div className="mc-detail-block">
                <div className="mc-block mono">WHY EACH FILE IS OUT</div>
                {Object.entries(data.by_reason)
                .sort((a, b) => b[1] - a[1])
                .map(([code, count]) => (<div className="mc-stat" key={code}>
                      <span className="mc-stat-name mono">{code}</span>
                      <Bar value={count} total={data.total}/>
                      <span className="mc-stat-n mono">{count}</span>
                    </div>))}
                <p className="mc-note mono">
                  Σ {Object.values(data.by_reason).reduce((a, b) => a + b, 0)} ={' '}
                  {data.total} uncatalogued
                </p>
              </div>

              <div className="mc-detail-block">
                <div className="mc-block mono">WHAT IS KNOWN ABOUT THEM</div>
                {Object.entries(data.known).map(([what, count]) => (<div className="mc-stat" key={what}>
                    <span className="mc-stat-name mono">{what.replace('_', ' ')}</span>
                    <Bar value={count} total={data.total}/>
                    <span className="mc-stat-n mono">
                      {count} / {data.total}
                    </span>
                  </div>))}
              </div>

              
              <p className="mc-note mono">
                A folder above is an <em>artist</em> folder; the reason
                “no catalogued files here” is counted per <em>album</em> subfolder. Both
                readings are true and answer different questions.
              </p>
            </>)}
        </div>

        <div className="mc-modal-foot mono">read only — nothing here changes anything</div>
      </div>
    </div>);
}
