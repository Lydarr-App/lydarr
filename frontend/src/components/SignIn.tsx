import { useState } from 'react';
import { api } from '../api/client';
import { BrandHead } from './BrandHead';
import { ErrorPanel } from './ErrorPanel';
import { useAction } from '../hooks/useAction';
import { UI_VERSION } from '../version';
const OLVIDO: Record<'except_local' | 'always', string> = {
    except_local: 'Forgot it? From one of your networks Lydarr opens without a password, and you can set a new one in Settings, General, Security.',
    always: 'Forgot it? With the API key you can set a new one through the API; without it, see “Locked out” in Lydarr’s docs/security.md.',
};
interface Props {
    onSignedIn: () => void;
    authMethod: 'except_local' | 'always';
    signInAvailable: boolean;
}
export function SignIn({ onSignedIn, authMethod, signInAvailable }: Props) {
    const [username, setUsername] = useState('');
    const [password, setPassword] = useState('');
    const { run, busy, failure } = useAction();
    async function submit(event: React.FormEvent) {
        event.preventDefault();
        await run(async () => {
            await api.post('/api/session', { username, password });
            onSignedIn();
        });
    }
    if (!signInAvailable) {
        return (<div className="gate quaver is-page">
        <div className="gate-card card">
          <BrandHead version={UI_VERSION} heading="h1"/>
          <p className="gate-note">
            Lydarr only opens from your networks. Open it from one of them, or set a username
            and password in Settings, General, Security.
          </p>
        </div>
      </div>);
    }
    return (<div className="gate quaver is-page">
      <form className="gate-card card" onSubmit={submit}>
        <BrandHead version={UI_VERSION} heading="h1"/>

        <ErrorPanel error={failure}/>

        <input className="input gate-input" value={username} onChange={(event) => setUsername(event.target.value)} placeholder="Username" autoComplete="username" autoFocus spellCheck={false}/>
        <input className="input gate-input" type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Password" autoComplete="current-password"/>
        <button className="btn btn-primary gate-button" type="submit" disabled={busy || !username || !password}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        <p className="gate-note">{OLVIDO[authMethod]}</p>
      </form>
    </div>);
}
