import type { ReactNode } from 'react';
export interface PageTab {
    key: string;
    label: string;
    title?: string;
    href?: string;
    extra?: ReactNode;
}
export function PageTabs({ label, tabs, active, onSelect, }: {
    label: string;
    tabs: PageTab[];
    active: string;
    onSelect?: (key: string) => void;
}) {
    return (<nav className="page-tabs" aria-label={label}>
      {tabs.map((tab) => {
            const activa = tab.key === active;
            const clase = `page-tab${activa ? ' is-active' : ''}`;
            const contenido = (<>
            {tab.label}
            {tab.extra}
          </>);
            return tab.href ? (<a key={tab.key} className={clase} href={tab.href} aria-current={activa ? 'page' : undefined} title={tab.title}>
            {contenido}
          </a>) : (<button key={tab.key} type="button" className={clase} aria-pressed={activa} title={tab.title} onClick={() => onSelect?.(tab.key)}>
            {contenido}
          </button>);
        })}
    </nav>);
}
