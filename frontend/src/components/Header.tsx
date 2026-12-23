import type { Route } from '../router';
import { enTabla } from '../services/tabla';
import { LogOut } from './LogOut';
const TITLES: Record<string, [
    string,
    string
]> = {
    artists: ['Library', 'artists in the Lidarr catalogue, with their lyric coverage'],
    artist: ['Library', 'artist detail · albums with coverage and catalogue completeness'],
    album: ['Library', 'album detail · one row per catalogued track'],
    coverage: ['Coverage', 'coverage computed over files present on disk, never over the catalogue'],
    review: ['Lyrics Review', 'cases the system cannot decide on its own'],
    uncataloged: [
        'My Own Collection',
        'what Lidarr does not catalogue, and what you decide to do with it',
    ],
    problems: ['Problem files', 'files that could not be read, and lyrics that failed validation'],
    'empty-folders': [
        'Empty folders',
        'folders with nothing left in them · removing one uses rmdir, so nothing inside can be lost',
    ],
    api: ['API & webhooks', 'how other apps talk to Lydarr, and whether they are doing it'],
    tasks: ['Tasks', 'scheduled maintenance. Nightly tasks are staggered on purpose, and they run in order'],
    backup: ['Backup', 'copies of the database · restoring one restarts Lydarr'],
    messages: ['Messages', 'conditions that need attention · cleared when resolved'],
    history: ['History', 'every action with a consequence · purged by age'],
    logs: ['Logs', 'rotating technical log · secrets are masked before writing'],
    settings: ['Settings', "Lydarr's own configuration"],
    about: ['About', 'version, paths and external tools'],
    editor: ['Lyric editor', 'planned for a later version'],
    contribute: ['Contribute to LRCLIB', 'planned for a later version'],
};
export function Header({ route, logOut, }: {
    route: Route;
    logOut?: {
        username: string | null;
        onSignedOut: () => void;
    };
}) {
    const vista = route.view || 'artists';
    const [title, subtitle] = enTabla(TITLES, vista) ?? [
        'Lydarr',
        '',
    ];
    return (<header className="header">
      
      <div className="header-heading">
        <h1 className="header-title">{title}</h1>
        <span className="header-subtitle mono">{subtitle}</span>
      </div>
      {logOut && <LogOut {...logOut}/>}
    </header>);
}
