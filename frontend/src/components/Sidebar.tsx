import { apiUrl } from '../api/client';
import { Icon } from './Iconos';
import type { Health } from '../api/types';
import { href, type Route } from '../router';
import { HiddenTag } from './HiddenTag';
import { SUBPAGES } from '../views/settings/definicion';
interface Item {
    key: string;
    label: string;
    soon?: boolean;
    badge?: 'uncataloged' | 'review' | 'messages' | 'problems' | 'empty_folders';
}
interface Group {
    label: string;
    items: Item[];
}
const GROUPS: Group[] = [
    {
        label: 'Library',
        items: [
            { key: 'artists', label: 'Artists' },
            { key: 'coverage', label: 'Coverage' },
            { key: 'uncataloged', label: 'My Own Collection', badge: 'uncataloged' },
            { key: 'problems', label: 'Problem files', badge: 'problems' },
            { key: 'empty-folders', label: 'Empty folders', badge: 'empty_folders' },
        ],
    },
    {
        label: 'Lyrics',
        items: [
            { key: 'review', label: 'Lyrics Review', badge: 'review' },
            { key: 'editor', label: 'Lyric editor', soon: true },
            { key: 'contribute', label: 'Contribute to LRCLIB', soon: true },
        ],
    },
    {
        label: 'Integration',
        items: [{ key: 'api', label: 'API & webhooks' }],
    },
    {
        label: 'System',
        items: [
            { key: 'tasks', label: 'Tasks' },
            { key: 'backup', label: 'Backup' },
            { key: 'messages', label: 'Messages', badge: 'messages' },
            { key: 'history', label: 'History' },
            { key: 'logs', label: 'Logs' },
            { key: 'settings', label: 'Settings' },
            { key: 'about', label: 'About' },
        ],
    },
];
function severity(badge: string, health: Health | null | undefined): string {
    if (badge !== 'messages')
        return '';
    const level = health?.counts?.messages_level;
    if (level === 'error')
        return ' is-err';
    if (level === 'warning')
        return ' is-warn';
    return '';
}
export function Sidebar({ route, health, collapsed, onToggle, }: {
    route: Route;
    health: Health | null;
    collapsed: boolean;
    onToggle: () => void;
}) {
    const active = route.view || 'artists';
    const showHidden = health?.show_hidden ?? false;
    return (<nav className="sidebar">
      <a className="sidebar-brand" href={href('artists')}>
        
        <div className="sidebar-brand-row">
          <img className="sidebar-mark" src={apiUrl("/brand/mark.svg")} alt="" width={28} height={28}/>
          
          <span className="sidebar-wordmark">Lydarr</span>
        </div>
        <div className="sidebar-slogan">lyrics for your Lidarr library</div>
      </a>

      <div className="sidebar-groups">
        {GROUPS.map((group) => (<div className="sidebar-group" key={group.label}>
            <div className="sidebar-group-label">{group.label}</div>
            {group.items.map((item) => (<div key={item.key}>
                <a className={`sidebar-item${active === item.key ? ' is-active' : ''}`} href={href(item.key)} title={collapsed ? item.label : undefined}>
                  <Icon name={item.key}/>
                  <span className="sidebar-text">{item.label}</span>
                  {item.soon && <span className="sidebar-soon">SOON</span>}
                  
                  {item.badge &&
                    typeof health?.counts?.[item.badge] === 'number' &&
                    (item.badge !== 'messages' || (health?.counts?.[item.badge] ?? 0) > 0) && (<span className={`sidebar-badge mono${severity(item.badge, health)}${health?.counts?.[item.badge] === 0 ? ' is-zero' : ''}`}>
                        {health?.counts?.[item.badge]}
                      </span>)}
                  {item.badge && (health?.counts?.[item.badge] ?? 0) > 0 && (<span className={`sidebar-dot${severity(item.badge, health)}`} aria-hidden="true"/>)}
                </a>

                {item.key === 'settings' && active === 'settings' && !collapsed && (<div className="sidebar-sub">
                    
                    {SUBPAGES.filter((page) => !(page.hidden || page.internal) || showHidden).map((page) => (<a key={page.key} className={`sidebar-subitem${(route.segments[1] ?? 'general') === page.key ? ' is-active' : ''}`} href={href('settings', page.key)}>
                        {page.title}
                        {page.hidden && <> <HiddenTag /></>}
                        {page.internal && <> <HiddenTag label="internal"/></>}
                      </a>))}
                  </div>)}
              </div>))}
          </div>))}
      </div>

      <StatusFoot health={health} collapsed={collapsed} onToggle={onToggle}/>
    </nav>);
}
function StatusFoot({ health, collapsed, onToggle, }: {
    health: Health | null;
    collapsed: boolean;
    onToggle: () => void;
}) {
    const openCircuit = Object.entries(health?.circuits ?? {}).find(([, circuit]) => circuit.state === 'open');
    let tone = 'ok';
    let text = 'all systems normal';
    if (!health) {
        tone = 'dim';
        text = 'connecting…';
    }
    else if (!health.configured) {
        tone = 'warn';
        text = 'not configured';
    }
    else if (openCircuit) {
        const [name, circuit] = openCircuit;
        tone = 'err';
        text = `${name} down · retry in ${Math.round(circuit.seconds_until_probe)} s`;
    }
    return (<div className="sidebar-foot">
      <span className={`dot dot-${tone}`} aria-hidden="true" title={collapsed ? text : undefined}/>
      <span className="sidebar-foot-text mono">{text}</span>
      <button className="sidebar-toggle" onClick={onToggle} aria-expanded={!collapsed} aria-label={collapsed ? 'Expand the menu' : 'Collapse the menu'} title={collapsed ? 'Expand the menu' : 'Collapse the menu'}>
        {collapsed ? '»' : '«'}
      </button>
    </div>);
}
