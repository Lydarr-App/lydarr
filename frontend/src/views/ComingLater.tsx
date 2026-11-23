import { enTabla } from '../services/tabla';
interface Plan {
    title: string;
    intro: string;
    points: string[];
    question: string;
}
const PLANS: Record<string, Plan> = {
    editor: {
        title: 'Lyric editor',
        intro: 'The most complex screen in the project, deliberately left for a later version. Its value is limited to the part of the catalogue with no coverage anywhere, which is exactly where nothing else can help.',
        points: [
            'Edit synced and plain lyrics side by side, with the timestamps aligned to playback.',
            'Nudge a whole block of timestamps at once, which is what most fixes need.',
            'Validate against the measured file duration before saving, the same check the scanner runs.',
            'Anything edited here is marked as manual and is never overwritten automatically.',
        ],
        question: 'Open question: whether the editor needs audio playback in the browser, which would mean streaming the file, or whether aligning against the waveform of the existing timestamps is enough.',
    },
    contribute: {
        title: 'Contribute to LRCLIB',
        intro: 'Lydarr takes from a community service. Giving back what is corrected here closes the loop, and it depends on the editor existing first.',
        points: [
            'Publish a lyric that was edited by hand back to LRCLIB.',
            'Always opt-in and per lyric — nothing is published automatically.',
            'Respect the same rate limits and User-Agent policy as every other request.',
            'Keep track of what was published, so the same correction is not sent twice.',
        ],
        question: 'Open question: what to do when the lyric already exists upstream with different content. Publishing a competing version may be worse than leaving it alone.',
    },
};
export function ComingLater({ which }: {
    which: string;
}) {
    const plan = enTabla(PLANS, which) ?? PLANS.editor;
    return (<div className="later card">
      <div className="later-tag mono">LATER VERSION</div>
      <h2 className="later-title">{plan.title}</h2>
      <p className="later-intro">{plan.intro}</p>
      <ul className="later-points">
        {plan.points.map((point) => (<li key={point}>
            <span className="later-bullet" aria-hidden="true"/>
            {point}
          </li>))}
      </ul>
      <p className="later-question mono">{plan.question}</p>
    </div>);
}
