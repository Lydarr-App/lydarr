import { useQuery } from '../api/hooks';
import { useReloadWhenDone } from '../hooks/useReloadWhenDone';
import { COVERAGE_LOCKS } from '../hooks/useRunningTasks';
import type { Freshness } from '../components/PanelFreshness';
import { PanelFreshness } from '../components/PanelFreshness';
import { PageTabs } from '../components/PageTabs';
import { Placeholder } from '../components/Placeholder';
import { href, navigate } from '../router';
import { AudioQuality, type AudioQuality as AudioQualityData } from './coverage/AudioQuality';
import { somethingNeedsYou, type NeedsYouCounts } from './coverage/espera';
import { Lyrics, type WorldLyrics } from './coverage/Lyrics';
import { NeedsYou } from './coverage/NeedsYou';
import { YourLibrary, type LibraryTotals } from './coverage/YourLibrary';
interface CoverageSummary {
    lyrics_coverage: WorldLyrics;
    lyrics_by_world: Record<'lidarr' | 'own' | 'loose', WorldLyrics>;
    own_collection_search?: boolean;
    library: LibraryTotals & {
        artists: number;
        albums: number;
        uncataloged: number;
        expected: number;
    };
    needs_you?: NeedsYouCounts;
    audio_quality: AudioQualityData;
    freshness: Freshness;
}
export function Coverage({ tab }: {
    tab?: string;
}) {
    const summary = useQuery<CoverageSummary>('/api/v1/coverage');
    useReloadWhenDone(COVERAGE_LOCKS, summary.reload);
    if (!summary.data)
        return <Placeholder query={summary} empty=""/>;
    const lib = summary.data.library;
    const activa = PESTANAS.find((p) => p.key === tab)?.key ?? 'library';
    const pendientes = somethingNeedsYou(summary.data.needs_you);
    return (<>
      <PanelFreshness freshness={summary.data.freshness}/>

      <PageTabs label="Coverage" active={activa} tabs={PESTANAS.map((p) => ({
            key: p.key,
            label: p.label,
            href: href('coverage', p.key),
            title: p.question,
            extra: p.key === 'needs' && pendientes && (<span className="pan-swatch" title="Something here is waiting for you" style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--warn)' }}/>),
        }))}/>

      {activa === 'library' && (<YourLibrary library={lib} freshness={summary.data.freshness} onNeedsYou={() => navigate('coverage', 'needs')}/>)}

      {activa === 'lyrics' && (<Lyrics total={summary.data.lyrics_coverage} byWorld={summary.data.lyrics_by_world} ownSearch={summary.data.own_collection_search ?? false} freshness={summary.data.freshness} onNeedsYou={() => navigate('coverage', 'needs')}/>)}

      {activa === 'quality' && (<AudioQuality quality={summary.data.audio_quality} needsYou={summary.data.needs_you} freshness={summary.data.freshness} onNeedsYou={() => navigate('coverage', 'needs')} onChanged={summary.reload}/>)}

      {activa === 'needs' && summary.data.needs_you && (<NeedsYou counts={summary.data.needs_you} freshness={summary.data.freshness}/>)}
    </>);
}
const PESTANAS = [
    { key: 'library', label: 'Your library', question: 'What do I have?' },
    { key: 'lyrics', label: 'Lyrics', question: 'How much of it has its lyric?' },
    { key: 'quality', label: 'Audio quality', question: 'How does it sound?' },
    { key: 'needs', label: 'Needs you', question: 'What is waiting for a decision of mine?' },
] as const;
