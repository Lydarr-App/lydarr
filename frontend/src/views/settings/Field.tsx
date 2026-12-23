import { use, useState, type ReactNode } from 'react';
import { api, setApiKey } from '../../api/client';
import { ConfirmPanel } from '../../components/ConfirmPanel';
import { ErrorPanel } from '../../components/ErrorPanel';
import { useAction } from '../../hooks/useAction';
import { TimezoneContext } from '../../hooks/useMoment';
import type { Row } from './definicion';
import { FolderField } from './FolderField';
import { KeptNames } from './KeptNames';
import { href } from '../../router';
import { ScheduleField } from '../../components/ScheduleField';
import { Toggle } from '../../components/Toggle';
import { useCopied } from '../../hooks/useCopied';
import { HiddenTag } from '../../components/HiddenTag';
import { LrclibServers } from '../../components/LrclibServers';
import { ArtistAliases } from './ArtistAliases';
import { RecycleSwitch } from './RecycleSwitch';
import { CREDENCIAL_DE } from '../../services/credenciales';
import { hostNamesWarning } from '../../services/hosts';
import { enConfigXml } from '../../services/configXml';
import { bindAddressWarning } from '../../services/escucha';
import { useShowHidden } from '../../hooks/useShowHidden';
const AVISOS: Record<NonNullable<Row['warn']>, (value: unknown, values: Record<string, unknown> | undefined, key: string) => string | null> = {
    'host-names': hostNamesWarning,
    'bind-address': bindAddressWarning,
    credential: (value, values, key) => {
        const url = Object.keys(CREDENCIAL_DE).find((clave) => CREDENCIAL_DE[clave] === key);
        return url && String(values?.[url] ?? '').trim() && !String(value ?? '')
            ? 'Required. A saved key only goes to the address it was saved with, so a new address needs it typed again.'
            : null;
    },
    'unreadable-extensions': (_value, values) => {
        const fuera = Array.isArray(values?.audio_extensions_ignored)
            ? values.audio_extensions_ignored.map(String)
            : [];
        if (!fuera.length)
            return null;
        const una = fuera.length === 1;
        return `Saved ${una ? 'extension' : 'extensions'} ${fuera.join(', ')} cannot be read and ${una ? 'is' : 'are'} ignored. Save to drop ${una ? 'it' : 'them'} and clear the notice.`;
    },
};
interface Props {
    onReload?: () => void;
    row: Row;
    value: unknown;
    onChange: (key: string, value: unknown) => void;
    values?: Readonly<Record<string, unknown>>;
    children?: ReactNode;
}
const EN_CONFIG_XML = 'Stored in config.xml, in your config folder. Changes saved here apply now; edits to the file by hand apply after a restart.';
export function Field({ row, value, onChange, onReload, values, children }: Props) {
    const ancha = row.control.kind === 'lrclib-servers' || row.control.kind === 'artist-aliases';
    const aviso = row.warn ? AVISOS[row.warn](value, values, row.key) : null;
    const showHidden = useShowHidden();
    return (<div className={ancha ? 'field field-wide' : 'field'}>
      
      <div className="field-label">
        <div className="field-name">
          {row.label}
          
          {row.hidden && <> <HiddenTag /></>}
          {row.internal && <> <HiddenTag label="internal"/></>}
          
          {row.restart && (<>
              {' '}
              <span className="chip mono chip-action is-remove">Requires restart</span>
            </>)}
          
          {showHidden && enConfigXml(row.key) && (<>
              {' '}
              <span className="chip mono chip-action" title={EN_CONFIG_XML}>
                config.xml
              </span>
            </>)}
        </div>
        {row.note && <div className="field-note">{capital(row.note)}</div>}
      </div>
      
      <fieldset className="field-control" disabled={row.enabledBy !== undefined && values?.[row.enabledBy] === false}>
        <Control row={row} value={value} onChange={onChange} onReload={onReload} values={values}/>
        {aviso && <div className="note note-warn field-warn">{aviso}</div>}
        {children}
      </fieldset>
    </div>);
}
function Control({ row, value, onChange, onReload, values }: Props) {
    const { control, key } = row;
    switch (control.kind) {
        case 'lrclib-servers':
            return (<LrclibServers mirrors={value} official={values?.lrclib_base_url} onChange={(espejos, oficial) => {
                    onChange('lrclib_mirrors', espejos);
                    onChange('lrclib_base_url', oficial);
                }}/>);
        case 'recycle-switch':
            return <RecycleSwitch value={value} onSaved={onReload}/>;
        case 'artist-aliases':
            return <ArtistAliases />;
        case 'kept-names':
            return <KeptNames value={value} onChange={(nombres) => onChange(key, nombres)}/>;
        case 'locked':
            return (<div className="toggle-row">
          <Toggle on disabled title={control.note}/>
          <span className="toggle-note mono">{control.note}</span>
        </div>);
        case 'fixed':
            return (<input className="input field-input" value={String(value ?? '')} disabled aria-label={row.label}/>);
        case 'elsewhere':
            return (<div className="field-elsewhere-row">
          {control.showValue && <span className="field-value mono">{String(value ?? '')}</span>}
          <a className="field-elsewhere" href={href(control.view)}>
            {control.text} →
          </a>
        </div>);
        case 'timezone':
            return <TimeZone />;
        case 'toggle':
            return (<Toggle on={Boolean(value)} onToggle={() => onChange(key, !value)} label={row.label}/>);
        case 'choice':
            return (<select className="select field-input" value={String(value ?? '')} onChange={(event) => onChange(key, event.target.value)}>
          {control.options.map((option) => (<option key={option.value} value={option.value}>
              {option.label}
            </option>))}
        </select>);
        case 'accent':
            return (<div className="accent-choice">
          {(['turquoise', 'coral'] as const).map((name) => (<button key={name} type="button" className={`accent-button${value === name ? ' is-active' : ''}`} onClick={() => onChange(key, name)}>
              <span className="accent-swatch" data-accent={name}/>
              {name}
            </button>))}
        </div>);
        case 'number':
            return (<div className="field-number">
          <input className="input field-input" type="number" value={String(value ?? '')} min={control.min} max={control.max} step={control.step} onChange={(event) => onChange(key, toNumber(event.target.value))}/>
          {control.unit && <span className="field-unit mono">{control.unit}</span>}
        </div>);
        case 'secret':
            return (<input className="input field-input" type="password" value={String(value ?? '')} placeholder="unchanged" spellCheck={false} autoComplete="new-password" onChange={(event) => onChange(key, event.target.value)}/>);
        case 'list':
            return (<input className="input field-input" value={Array.isArray(value) ? value.join(', ') : String(value ?? '')} placeholder={control.placeholder} spellCheck={false} onChange={(event) => onChange(key, event.target.value)}/>);
        case 'cron':
            return (<ScheduleField value={String(value ?? '')} onChange={(cron) => onChange(key, cron)}/>);
        case 'password':
            return (<div className="field-stack">
          <Password value={String(value ?? '')} label={row.label} onChange={(next) => onChange(key, next)}/>
          {control.removable && <RemoveSignIn onReload={onReload}/>}
        </div>);
        case 'minutes':
            return (<div className="unit-field">
          <input className="input field-input" type="number" value={String(toMinutes(value))} min={control.min} max={control.max} onChange={(event) => onChange(key, fromMinutes(event.target.value))}/>
          <span className="unit mono">min</span>
        </div>);
        case 'megabytes':
            return (<div className="unit-field">
          <input className="input field-input" type="number" value={String(toMegabytes(value))} min={control.min} max={control.max} onChange={(event) => onChange(key, fromMegabytes(event.target.value))}/>
          <span className="unit mono">MB</span>
        </div>);
        case 'reveal':
            return (<Revealed settingKey={key} value={String(value ?? '')} label={row.label} onReload={onReload}/>);
        case 'folder':
            return (<FolderField value={String(value ?? '')} relative={control.relative} scope={control.scope} onChange={(path) => onChange(key, path)}/>);
        default:
            return (<input className="input field-input" value={String(value ?? '')} placeholder={control.placeholder} spellCheck={false} aria-label={row.label} onChange={(event) => onChange(key, event.target.value)}/>);
    }
}
const REGENERABLE: Record<string, {
    url: string;
    warning: string;
    adopt?: (nueva: string) => void;
}> = {
    api_key: {
        url: '/api/v1/settings/api-key/regenerate',
        warning: 'Apps using the current key will stop working until you give them the new one.',
        adopt: (nueva) => setApiKey(nueva),
    },
    webhook_token: {
        url: '/api/v1/settings/webhook-token/regenerate',
        warning: 'Lidarr cannot tell Lydarr about changes until you paste the new token in its Webhook connection.',
    },
};
function Revealed({ settingKey, value, label, onReload, }: {
    settingKey: string;
    value: string;
    label: string;
    onReload?: () => void;
}) {
    const regenerable = REGENERABLE[settingKey];
    const { copied, copy: copiar } = useCopied();
    const [actual, setActual] = useState<string | null>(null);
    const [confirmando, setConfirmando] = useState(false);
    const regenerar = useAction<void>();
    const clave = actual ?? value;
    async function copy() {
        await copiar(clave);
    }
    return (<div className="field-stack">
      
      <input className="input field-input" value={clave} readOnly spellCheck={false} aria-label={label} onFocus={(event) => event.target.select()}/>
      <div className="reveal-actions">
        <button className="btn" onClick={copy} disabled={!clave}>
          {copied ? 'Copied' : 'Copy'}
        </button>
        
        {regenerable && !confirmando && (<button className="btn" onClick={() => setConfirmando(true)} disabled={regenerar.busy}>
            {regenerar.busy ? 'Regenerating…' : 'Regenerate'}
          </button>)}
      </div>
      {regenerable && confirmando && (<ConfirmPanel warning={regenerable.warning} confirmLabel="Regenerate" onCancel={() => setConfirmando(false)} onConfirm={() => {
                setConfirmando(false);
                regenerar.run(async () => {
                    const respuesta = await api.post<Record<string, string>>(regenerable.url, {});
                    const nueva = respuesta[settingKey];
                    regenerable.adopt?.(nueva);
                    setActual(nueva);
                    onReload?.();
                }, 'regenerate');
            }}/>)}
      <ErrorPanel error={regenerar.failure}/>
    </div>);
}
function RemoveSignIn({ onReload }: {
    onReload?: () => void;
}) {
    const [confirmando, setConfirmando] = useState(false);
    const [hecho, setHecho] = useState<string | null>(null);
    const quitar = useAction<void>();
    return (<>
      {!confirmando && (<div className="reveal-actions">
          <button className="btn" onClick={() => setConfirmando(true)} disabled={quitar.busy}>
            {quitar.busy ? 'Removing…' : 'Remove sign-in'}
          </button>
          {hecho && <span className="field-note">{hecho}</span>}
        </div>)}
      {confirmando && (<ConfirmPanel warning="The username and password go away. From outside your networks, Lydarr will not open until you set new ones." confirmLabel="Remove sign-in" onCancel={() => setConfirmando(false)} onConfirm={() => {
                setConfirmando(false);
                quitar.run(async () => {
                    const respuesta = await api.post<{
                        removed: boolean;
                    }>('/api/v1/settings/sign-in/remove', {});
                    setHecho(respuesta.removed ? 'Removed.' : 'There was no sign-in to remove.');
                    onReload?.();
                }, 'remove-sign-in');
            }}/>)}
      <ErrorPanel error={quitar.failure}/>
    </>);
}
function Password({ value, label, onChange, }: {
    value: string;
    label: string;
    onChange: (value: string) => void;
}) {
    const [visible, setVisible] = useState(false);
    return (<div className="reveal">
      <input className="input reveal-value" type={visible ? 'text' : 'password'} value={value} placeholder="unchanged" spellCheck={false} autoComplete="new-password" aria-label={label} onChange={(event) => onChange(event.target.value)}/>
      <button className="btn" onClick={() => setVisible(!visible)} aria-label={visible ? 'Hide' : 'Show'} title={visible ? 'Hide' : 'Show'}>
        {visible ? '🙈' : '👁'}
      </button>
    </div>);
}
const SECONDS_IN_MINUTE = 60;
function toMinutes(value: unknown): number | string {
    const seconds = Number(value);
    return Number.isFinite(seconds) ? Math.round(seconds / SECONDS_IN_MINUTE) : '';
}
function fromMinutes(raw: string): number | string {
    if (raw === '')
        return raw;
    const minutes = Number(raw);
    return Number.isNaN(minutes) ? raw : Math.round(minutes * SECONDS_IN_MINUTE);
}
const BYTES_IN_MEGABYTE = 1024 * 1024;
function toMegabytes(value: unknown): number | string {
    const bytes = Number(value);
    if (!Number.isFinite(bytes))
        return '';
    return Math.round((bytes / BYTES_IN_MEGABYTE) * 10) / 10;
}
function fromMegabytes(raw: string): number | string {
    if (raw === '')
        return raw;
    const megabytes = Number(raw);
    return Number.isNaN(megabytes) ? raw : Math.round(megabytes * BYTES_IN_MEGABYTE);
}
function toNumber(raw: string): number | string {
    if (raw === '')
        return raw;
    const parsed = Number(raw);
    return Number.isNaN(parsed) ? raw : parsed;
}
function capital(texto: string): string {
    return texto.charAt(0).toUpperCase() + texto.slice(1);
}
function TimeZone() {
    const zona = use(TimezoneContext);
    return <span className="field-value mono">{zona ?? '—'}</span>;
}
