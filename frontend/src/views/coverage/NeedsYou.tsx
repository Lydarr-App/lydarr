import { WorldLabel } from '../../components/WorldLabel';
import type { Freshness } from '../../components/PanelFreshness';
import { useRelativeMoment } from '../../hooks/useMoment';
import { abiertas, aplica, ARCHIVOS, LETRAS, type Fila, type Mundo, type NeedsYouCounts } from './espera';
import { formatCount } from '../../services/cifras';
const f = (n: number) => formatCount(n);
export function NeedsYou({ counts, freshness }: {
    counts: NeedsYouCounts;
    freshness: Freshness;
}) {
    const hace = useRelativeMoment();
    const fuente = `Read from the files · last scan ${hace(freshness.disk_scan.at)} · and Lydarr's lyric records · last reconcile ${hace(freshness.reconcile.at)}`;
    const lid = abiertas(counts, 'lidarr');
    const propia = abiertas(counts, 'own');
    const abiertasTodas = lid.abiertas + propia.abiertas;
    const todas = lid.todas + propia.todas;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Needs you</span>
        <span className="pan-section-note">what is waiting for a decision of yours, and where to make it</span>
      </div>
      <div className="cov-body" style={{ padding: '18px 18px 14px' }}>
        <div className="cov-hero">
          <span className="cov-hero-n" title={fuente}>
            {f(abiertasTodas)}
          </span>
          <span className="cov-hero-label">{abiertasTodas === 1 ? 'thing needs you' : 'things need you'}</span>
          <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            {f(todas - abiertasTodas)} of {f(todas)} checks are clear
          </span>
        </div>
      </div>
      <div className="cov-by-world">
        <ColumnaDeMundo nombre="LIDARR" color="var(--cov-lidarr)" mundo="lidarr" counts={counts} abiertas={lid.abiertas}/>
        <ColumnaDeMundo nombre="YOUR OWN COLLECTION" color="var(--cov-own)" mundo="own" counts={counts} abiertas={propia.abiertas}/>
      </div>
      <div className="pan-foot" style={{ margin: 0, padding: '10px 18px 14px', background: 'var(--bg-panel)' }}>
        Coverage only counts; each link opens the screen where you act. A zero means nothing to do.
      </div>
    </section>);
}
function ColumnaDeMundo({ nombre, color, mundo, counts, abiertas, }: {
    nombre: string;
    color: string;
    mundo: Mundo;
    counts: NeedsYouCounts;
    abiertas: number;
}) {
    return (<div className="cov-ny-world">
      <div className="cov-ny-head">
        <WorldLabel label={nombre} color={color}/>
        <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {abiertas ? `${f(abiertas)} open` : 'all clear'}
        </span>
      </div>
      <div className="pan-headline-label cov-ny-group">LYRICS</div>
      {LETRAS.map((r) => (<FilaDeEspera key={r.key} fila={r} mundo={mundo} n={counts[mundo][r.key] ?? 0}/>))}
      <div className="pan-headline-label cov-ny-group">FILES</div>
      {ARCHIVOS.map((r) => (<FilaDeEspera key={r.key} fila={r} mundo={mundo} n={counts[mundo][r.key] ?? 0}/>))}
    </div>);
}
function FilaDeEspera({ fila, mundo, n }: {
    fila: Fila;
    mundo: Mundo;
    n: number;
}) {
    if (!aplica(fila, mundo)) {
        return (<div className="cov-ny-row is-zero">
        <span className="cov-ny-n" style={{ color: 'var(--text-dimmest)' }}>
          —
        </span>
        <span className="cov-ny-text">
          <span className="cov-ny-label">{fila.label}</span>
          <span className="cov-ny-sub">{fila.na}</span>
        </span>
        <span />
      </div>);
    }
    const contenido = (<>
      <span className="cov-ny-n" style={{ color: n ? fila.tone : 'var(--text-dimmest)' }}>
        {f(n)}
      </span>
      <span className="cov-ny-text">
        <span className="cov-ny-label">{fila.label}</span>
        <span className="cov-ny-sub">{n ? fila.sub : 'Nothing to do.'}</span>
      </span>
      <span className="cov-ny-link">{n ? fila.link : ''}</span>
    </>);
    return n ? (<a className="cov-ny-row" href={fila.to}>
      {contenido}
    </a>) : (<div className="cov-ny-row is-zero">{contenido}</div>);
}
