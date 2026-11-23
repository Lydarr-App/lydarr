import { Sparkline } from './Sparkline';
import { formatCount } from '../services/cifras';
export interface DeltaCard {
    label: string;
    now: number | null;
    change: number | null;
    unit?: string;
    series: (number | null)[];
    color: string;
    note: string;
}
function cambio(card: DeltaCard): {
    text: string;
    color: string;
} {
    if (card.change === null)
        return { text: 'no baseline', color: 'var(--text-dimmest)' };
    if (card.change === 0)
        return { text: 'no change', color: 'var(--text-dimmest)' };
    const signo = card.change > 0 ? '+' : '−';
    return { text: `${signo}${formatCount(Math.abs(card.change))}`, color: card.color };
}
export function PanelDeltas({ cards, note }: {
    cards: DeltaCard[];
    note: string;
}) {
    return (<div className="pan-block pan-block-inset">
      <div className="pan-block-head">
        <span className="pan-block-title">SINCE THE PREVIOUS SNAPSHOT</span>
        <span className="pan-block-note">{note}</span>
      </div>
      <div className="pan-deltas">
        {cards.map((card) => {
            const c = cambio(card);
            return (<div className="pan-delta" key={card.label} title={card.note}>
              <div className="pan-delta-now">
                {card.now === null
                    ? c.text
                    : formatCount(card.now)}
              </div>
              <div className="pan-delta-change" style={{ color: c.color }}>
                {card.now === null ? (card.unit ?? '') : c.text}
              </div>
              <div className="pan-delta-label">{card.label}</div>
              <Sparkline values={card.series} color={card.color} label={card.label}/>
            </div>);
        })}
      </div>
    </div>);
}
