import { apiUrl } from '../../api/client';
import { UI_BUILD } from '../../version';
const FLUJO: {
    name: string;
    what: string;
    glyph?: string;
    arrow?: string;
    plex?: boolean;
}[] = [
    { name: 'Lidarr', what: 'the catalogue', glyph: 'L', arrow: '→' },
    { name: 'Lydarr', what: 'matches and writes', arrow: '←' },
    { name: 'LRCLIB', what: 'the lyrics', glyph: '♪', arrow: '→' },
    { name: '.lrc', what: 'next to the audio', glyph: '.lrc', arrow: '→' },
    { name: 'Your player', what: 'shows them in time', glyph: '▶', plex: true },
];
const BLOQUES: {
    title: string;
    lines: string[];
}[] = [
    {
        title: 'To start',
        lines: [
            'Two things: the connection to Lidarr, and where Lydarr sees your music. Everything else is optional.',
        ],
    },
    {
        title: 'Have at hand',
        lines: [
            'Lidarr’s address and API key.',
            'Your music mounted at the same path as in Lidarr — the most common mistake.',
            'If you use Plex, its token.',
        ],
    },
    {
        title: 'What it does with your library',
        lines: [
            'Writes .lrc and .txt files next to the audio. It never touches the audio, unless you choose embedded lyrics.',
            'It only talks to Lidarr, LRCLIB and, if you want, Plex.',
        ],
    },
    {
        title: 'How long it takes',
        lines: ['The first pass is the long one. After that it only looks at what is new.'],
    },
];
function fechaDeCompilacion(): string | null {
    const [anio, mes, dia] = UI_BUILD.split('.');
    return anio && mes && dia ? `${dia}.${mes}.${anio}` : null;
}
export function Welcome({ version, onStart }: {
    version: string;
    onStart: () => void;
}) {
    const fecha = fechaDeCompilacion();
    const marca = apiUrl('/brand/mark.svg');
    return (<div className="setup-scroll">
      <div className="setup-welcome">
        <div className="setup-welcome-head">
          <img src={marca} alt="" width={64} height={64}/>
          <div className="setup-welcome-title">
            <h1>Welcome to Lydarr</h1>
            <p>Synced lyrics for your Lidarr library, written next to every song.</p>
          </div>
        </div>

        <div className="card setup-welcome-flow" aria-label="How Lydarr fits together">
          {FLUJO.map((paso) => (<div className="setup-welcome-step" key={paso.name}>
              <div className={`setup-welcome-box${paso.glyph ? '' : ' is-lydarr'}`}>
                {paso.glyph ? (<span className="mono">{paso.glyph}</span>) : (<img src={marca} alt="" width={26} height={26}/>)}
              </div>
              <span className="setup-welcome-name">{paso.name}</span>
              <span className="setup-welcome-what">{paso.what}</span>
              {paso.arrow && (<span className="setup-welcome-arrow mono" aria-hidden="true">
                  {paso.arrow}
                </span>)}
              {paso.plex && <span className="setup-welcome-plex">+ Plex, optional</span>}
            </div>))}
        </div>

        <div className="setup-welcome-blocks">
          {BLOQUES.map((bloque) => (<div className="card setup-welcome-block" key={bloque.title}>
              <span className="label">{bloque.title}</span>
              {bloque.lines.map((linea) => (<span key={linea}>{linea}</span>))}
            </div>))}
        </div>

        <div className="setup-welcome-foot">
          <button className="btn btn-primary btn-big" onClick={onStart}>
            Set up Lydarr
          </button>
          <span className="mono setup-welcome-version">
            Lydarr {version}
            {fecha && ` · ${fecha}`}
          </span>
        </div>
      </div>
    </div>);
}
