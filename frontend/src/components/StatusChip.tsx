import { enTabla } from '../services/tabla';
interface Style {
    label: string;
    background: string;
    color: string;
}
const STYLES: Record<string, Style> = {
    synced: { label: 'Synced', background: 'rgba(34,193,176,.14)', color: '#3fd6c4' },
    resolved_via_work: {
        label: 'Resolved via Work',
        background: 'rgba(34,193,176,.10)',
        color: '#3fd6c4',
    },
    plain: { label: 'Plain', background: 'rgba(111,142,242,.14)', color: '#8fa6f5' },
    instrumental: { label: 'Instrumental', background: 'rgba(176,140,240,.14)', color: '#c0a3f4' },
    possible_instrumental: {
        label: 'Possible Instrumental',
        background: 'rgba(176,140,240,.10)',
        color: '#a78ad8',
    },
    instrumental_confirmed: {
        label: 'Instrumental Confirmed',
        background: 'rgba(176,140,240,.14)',
        color: '#c0a3f4',
    },
    not_found: { label: 'Not Found', background: 'rgba(255,255,255,.05)', color: '#8d949c' },
    review: { label: 'Review', background: 'rgba(232,176,75,.14)', color: '#e8b04b' },
    medley: { label: 'Medley', background: 'rgba(232,176,75,.10)', color: '#d3a45f' },
    other_version: {
        label: 'Another Version',
        background: 'rgba(232,176,75,.14)',
        color: '#e8b04b',
    },
    ends_early: { label: 'Ends Early', background: 'rgba(232,176,75,.10)', color: '#d3a45f' },
    synced_available: {
        label: 'Synced Available',
        background: 'rgba(232,176,75,.14)',
        color: '#e8b04b',
    },
    provenance_doubt: {
        label: 'Signed as Yours',
        background: 'rgba(232,176,75,.14)',
        color: '#e8b04b',
    },
    not_a_cover: { label: 'Not a Cover', background: 'rgba(255,255,255,.05)', color: '#8d949c' },
    no_work: { label: 'No Work Found', background: 'rgba(255,255,255,.05)', color: '#8d949c' },
    work_without_lyrics: {
        label: 'Work Without Lyrics',
        background: 'rgba(255,255,255,.05)',
        color: '#8d949c',
    },
    work_ambiguous: {
        label: 'Work Ambiguous',
        background: 'rgba(232,176,75,.14)',
        color: '#e8b04b',
    },
    validation_failed: {
        label: 'Validation Failed',
        background: 'rgba(226,86,77,.14)',
        color: '#ef7a71',
    },
};
const UNSEARCHED: Style = {
    label: 'Not Searched',
    background: 'rgba(255,255,255,.03)',
    color: '#6e757d',
};
function styleOf(status: string | null): Style {
    return status ? (enTabla(STYLES, status) ?? fallback(status)) : UNSEARCHED;
}
export function statusLabel(status: string | null): string {
    return styleOf(status).label;
}
export function StatusChip({ status }: {
    status: string | null;
}) {
    const style = styleOf(status);
    return (<span className="chip mono" style={{ background: style.background, color: style.color }} title={status ?? 'no lyrics record'}>
      {style.label}
    </span>);
}
function fallback(status: string): Style {
    return { label: status.replace(/_/g, ' '), background: 'rgba(255,255,255,.05)', color: '#8d949c' };
}
