import type { ReactNode } from 'react';
interface KpiBar {
    written: number;
    waiting: number;
    total: number;
}
export function DetailKpi({ label, value, sub, detail, waiting = false, bar, }: {
    label: string;
    value: ReactNode;
    sub: string;
    detail?: string;
    waiting?: boolean;
    bar?: KpiBar;
}) {
    return (<div className="detail-kpi" title={detail}>
      <div className="label">{label}</div>
      <div className="detail-kpi-value">{value}</div>
      {bar && <KpiBarra {...bar}/>}
      
      <div className={`detail-kpi-sub mono${waiting ? ' is-waiting' : ''}`}>
        {sub.split(' · ').map((parte) => (<span className="detail-kpi-sub-part" key={parte}>
            {parte}
          </span>))}
      </div>
    </div>);
}
function KpiBarra({ written, waiting, total }: KpiBar) {
    if (total <= 0)
        return null;
    const parte = (cuantos: number) => `${Math.max(0, (100 * cuantos) / total)}%`;
    return (<div className="detail-kpi-bar">
      <span style={{ width: parte(written), background: 'var(--ac)' }}/>
      {waiting > 0 && <span style={{ width: parte(waiting), background: 'var(--warn)' }}/>}
    </div>);
}
