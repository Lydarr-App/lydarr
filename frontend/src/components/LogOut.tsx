import { api, setApiKey } from '../api/client';
import { useAction } from '../hooks/useAction';
import { Icon } from './Iconos';
export function LogOut({ username, onSignedOut, }: {
    username: string | null;
    onSignedOut: () => void;
}) {
    const { run, busy, failure } = useAction();
    return (<div className="logout mono">
      {failure ? (<span className="logout-error" role="alert" title={failure}>
          Could not log out: {failure}
        </span>) : (<span className="logout-user" title={username ?? undefined}>
          {username}
        </span>)}
      <button className="logout-button" title="Log out" aria-label="Log out" disabled={busy} onClick={() => run(async () => {
            await api.delete('/api/session');
            setApiKey('');
            onSignedOut();
        })}>
        <Icon name="log-out"/>
      </button>
    </div>);
}
