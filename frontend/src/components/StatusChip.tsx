import { enTabla } from '../services/tabla';
type Tone = 'synced' | 'via-work' | 'plain' | 'inst' | 'inst-maybe' | 'decide' | 'decide-soft' | 'none' | 'err' | 'unsearched';
interface Style {
    label: string;
    tone: Tone;
}
const STYLES: Record<string, Style> = {
    synced: { label: 'Synced', tone: 'synced' },
    resolved_via_work: { label: 'Resolved via Work', tone: 'via-work' },
    plain: { label: 'Plain', tone: 'plain' },
    instrumental: { label: 'Instrumental', tone: 'inst' },
    possible_instrumental: { label: 'Possible Instrumental', tone: 'inst-maybe' },
    instrumental_confirmed: { label: 'Instrumental Confirmed', tone: 'inst' },
    not_found: { label: 'Not Found', tone: 'none' },
    review: { label: 'Review', tone: 'decide' },
    medley: { label: 'Medley', tone: 'decide-soft' },
    other_version: { label: 'Another Version', tone: 'decide' },
    ends_early: { label: 'Ends Early', tone: 'decide-soft' },
    synced_available: { label: 'Synced Available', tone: 'decide' },
    provenance_doubt: { label: 'Signed as Yours', tone: 'decide' },
    not_a_cover: { label: 'Not a Cover', tone: 'none' },
    no_work: { label: 'No Work Found', tone: 'none' },
    work_without_lyrics: { label: 'Work Without Lyrics', tone: 'none' },
    work_ambiguous: { label: 'Work Ambiguous', tone: 'decide' },
    validation_failed: { label: 'Validation Failed', tone: 'err' },
};
const UNSEARCHED: Style = { label: 'Not Searched', tone: 'unsearched' };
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
    return (<span className={`chip mono state-chip is-${style.tone}`} title={status ?? 'no lyrics record'}>
      {style.label}
    </span>);
}
function fallback(status: string): Style {
    return { label: status.replace(/_/g, ' '), tone: 'none' };
}
