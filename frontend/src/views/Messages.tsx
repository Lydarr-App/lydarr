import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import type { SystemMessage } from '../api/types';
import { Placeholder } from '../components/Placeholder';
import { useMoment } from '../hooks/useMoment';
import { href } from '../router';
import { detailText, levelName, present, tone } from './mensajes';
import { ErrorPanel } from '../components/ErrorPanel';
import { useAction } from '../hooks/useAction';
import { formatCount } from '../services/cifras';
import { SONDEO_NORMAL_MS } from '../services/sondeo';
export function Messages() {
    const moment = useMoment();
    const messages = useQuery<{
        items: SystemMessage[];
        unread: number;
    }>('/api/v1/messages', undefined, SONDEO_NORMAL_MS);
    const { run: accion, failure } = useAction();
    async function markRead(path: string) {
        await accion(async () => {
            await api.delete(path);
            messages.reload();
        }, path);
    }
    if (!messages.data)
        return <Placeholder query={messages} empty=""/>;
    if (messages.data.items.length === 0) {
        return (<div className="placeholder">
        Nothing needs attention. Messages appear while a condition lasts and clear themselves
        when it is resolved. The ones you mark as read stay here for a few days, then only in
        History.
      </div>);
    }
    return (<>
      <ErrorPanel error={failure}/>

      
      {messages.data.unread > 1 && (<div className="section-head">
          <span className="section-note">
            Marking one as read does not resolve it — if the next check finds it again, it
            comes back unread and its count goes up.
          </span>
          <button className="btn" onClick={() => markRead('/api/v1/messages')}>
            Mark all as read
          </button>
        </div>)}

      {messages.data.items.map((message) => {
            const { title, action } = present(message.key);
            return (<div className={`card message${message.read_at ? ' is-read' : ''}`} key={message.id} style={{ borderLeft: `2px solid var(--${tone(message.level)})` }}>
          
          <span className={`dot dot-${tone(message.level)}`} role="img" aria-label={levelName(message.level)} title={levelName(message.level)}/>
          <div className="message-body">
            <div className="message-title" style={{ color: `var(--${tone(message.level)})` }}>
              {title}
              
              {message.occurrences > 1 && (<span className="message-count mono" title={`Detected ${formatCount(message.occurrences)} times without being resolved`}>
                  {' '}
                  ({formatCount(message.occurrences)})
                </span>)}
            </div>
            <p className="message-text">{detailText(message.detail, message.key)}</p>
            <div className="message-age mono">
              since {moment(message.since)} · last seen {moment(message.last_seen)}
              {message.read_at && <> · read {moment(message.read_at)}</>}
            </div>
          </div>
          <div className="message-actions">
            {action && (<a className="btn btn-primary" href={href(...action.segments)}>
                {action.label}
              </a>)}
            
            {!message.read_at && (<button className="btn" onClick={() => markRead(`/api/v1/messages/${message.id}`)}>
                Mark as read
              </button>)}
          </div>
        </div>);
        })}
    </>);
}
