import { enTabla } from '../services/tabla';
interface IconProps {
    name: string;
}
const PATHS: Record<string, string> = {
    artists: 'M9 18V5l12-2v13 M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M18 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6',
    coverage: 'M12 21a9 9 0 1 1 0-18 M12 3a9 9 0 0 1 0 18 M12 3v18',
    uncataloged: 'M5 21V4h9l1 2h5v9h-6l-1-2H5',
    problems: 'M12 4 2.5 20h19z M12 10v4 M12 17.4v.2',
    'empty-folders': 'M3.5 19.5V6a1.5 1.5 0 0 1 1.5-1.5h4.2l2 2.5h8.3A1.5 1.5 0 0 1 21 8.5v11a1.5 1.5 0 0 1-1.5 1.5h-15a1.5 1.5 0 0 1-1.5-1.5z M9.5 14.5h5',
    review: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18 M12 16a4 4 0 1 1 0-8 4 4 0 0 1 0 8',
    editor: 'M4 20h4L19.5 8.5a2.1 2.1 0 0 0-3-3L5 17v3',
    contribute: 'M12 19V5 M6 11l6-6 6 6 M4 21h16',
    api: 'M4 8h13l-3-3 M20 16H7l3 3',
    tasks: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18 M12 7v5.2l3.2 2',
    backup: 'M5 6c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3z M5 6v6c0 1.7 3.1 3 7 3 M19 6v4 M5 12v6c0 1.7 3.1 3 7 3 M15 17a3 3 0 1 0 3-3h-2 M17 12l-1 2 2 1',
    messages: 'M4 5h16a1.5 1.5 0 0 1 1.5 1.5v11A1.5 1.5 0 0 1 20 19H4a1.5 1.5 0 0 1-1.5-1.5v-11A1.5 1.5 0 0 1 4 5z M3 7l9 6 9-6',
    history: 'M3.5 12a8.5 8.5 0 1 0 2.6-6.1 M3 4v5h5 M12 8v4.3l3 1.8',
    logs: 'M4 5h16 M4 10h16 M4 15h11 M4 20h7',
    settings: 'M12 15.2a3.2 3.2 0 1 1 0-6.4 3.2 3.2 0 0 1 0 6.4 M12 2.5v3 M12 18.5v3 M2.5 12h3 M18.5 12h3 M5.2 5.2l2.1 2.1 M16.7 16.7l2.1 2.1 M18.8 5.2l-2.1 2.1 M7.3 16.7l-2.1 2.1',
    about: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18 M12 11v5 M12 7.6v.2',
    'log-out': 'M12 3v9 M6.3 6.8a8 8 0 1 0 11.4 0',
};
export function Icon({ name }: IconProps) {
    const path = enTabla(PATHS, name);
    if (!path)
        return <span className="sidebar-icon" aria-hidden="true"/>;
    return (<svg className="sidebar-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {path.split(' M').map((piece, index) => (<path key={index} d={index === 0 ? piece : `M${piece}`}/>))}
    </svg>);
}
