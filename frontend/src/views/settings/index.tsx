import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Settings } from '../../api/types';
import { Placeholder } from '../../components/Placeholder';
import { SUBPAGES } from './definicion';
import { HiddenTag } from '../../components/HiddenTag';
import { useShowHidden } from '../../hooks/useShowHidden';
import { Field } from './Field';
import { OwnFoldersIntro, RootFolders } from '../../components/RootFolders';
import { ConnectPage } from './ConnectPage';
import { LidarrIntro, LidarrPage } from './LidarrPage';
import { UnsavedChanges } from '../../components/UnsavedChanges';
import { useUnsavedGuard } from '../../hooks/useUnsavedGuard';
import { ErrorPanel } from '../../components/ErrorPanel';
import { RestartAction } from '../../components/RestartAction';
import { useAction } from '../../hooks/useAction';
import { applyAccent } from '../../hooks/useAccent';
import { useAjustes } from '../../hooks/useAjustes';
import { useFormulario } from '../../hooks/useFormulario';
import { conPendientes, DESTINOS, PROPIAS, conDestino, destinosDelBorrador, guardarBorrador, } from '../../services/borrador';
import { EmbeddedLyricsExisting, type EmbeddedAction } from './EmbeddedLyricsExisting';
export function SettingsView({ page }: {
    page: string;
}) {
    const settings = useAjustes();
    const stored = settings.data;
    const form = useFormulario({
        guardados: (stored as Record<string, unknown> | null) ?? null,
        releer: settings.reload,
    });
    const [pendientes, setPendientes] = useState<string[] | null>(null);
    const draft = conPendientes(form.borrador, pendientes);
    const dirty = form.dirty || pendientes !== null;
    const { run, busy: saving, failure, clear } = useAction();
    const [saved, setSaved] = useState(false);
    const [guardados, setGuardados] = useState(0);
    const releyendo = useRef<unknown>(null);
    useEffect(() => {
        if (releyendo.current === null || stored === releyendo.current)
            return;
        releyendo.current = null;
        setGuardados((anterior) => anterior + 1);
    }, [stored]);
    const [incrustada, setIncrustada] = useState<EmbeddedAction | null>(null);
    const cerrarIncrustada = useCallback(() => setIncrustada(null), []);
    const current = form.valores as Settings & Record<string, unknown>;
    const destinos = useMemo(() => destinosDelBorrador(draft), [draft]);
    useEffect(() => {
        applyAccent(current.accent);
    }, [current.accent]);
    const { cambio, descartar, guardadas } = form;
    const { sembrar } = form;
    useEffect(() => {
        if (!stored || page !== 'library')
            return;
        const fuera = stored.audio_extensions_ignored;
        if (Array.isArray(fuera) && fuera.length > 0)
            sembrar('audio_extensions', stored.audio_extensions);
    }, [stored, page, sembrar]);
    const change = useCallback((key: string, value: unknown) => {
        cambio(key, value);
        setSaved(false);
    }, [cambio]);
    const discard = useCallback(() => {
        descartar();
        setPendientes(null);
        setGuardados((anterior) => anterior + 1);
        setSaved(false);
        clear();
        applyAccent(stored?.accent);
    }, [stored?.accent, clear, descartar]);
    const save = useCallback(async () => {
        const nuevo = draft.embedded_lyrics;
        const pregunta: EmbeddedAction | null = (nuevo === 'remove' || nuevo === 'replace') && nuevo !== stored?.embedded_lyrics
            ? nuevo
            : null;
        const guardado = await run(async () => {
            await guardarBorrador(draft, (ajustes) => guardadas((k) => k in ajustes));
            if (pregunta)
                setIncrustada(pregunta);
            applyAccent(draft.accent, true);
            releyendo.current = stored;
            guardadas(() => true);
            setPendientes(null);
            setSaved(true);
            return true;
        });
        return guardado === true;
    }, [draft, stored, run, guardadas]);
    const pending = useUnsavedGuard({ dirty, origin: `#/settings/${page}`, onDiscard: discard });
    const showHidden = useShowHidden();
    const visible = (item: {
        hidden?: boolean;
        internal?: boolean;
    }) => !(item.hidden || item.internal) || showHidden;
    const subpage = SUBPAGES.find((item) => item.key === page && visible(item)) ?? SUBPAGES[0];
    if (!stored)
        return <Placeholder query={settings} empty=""/>;
    return (<>
      <div className="settings-head">
        
        <h2 className="settings-title">
          {subpage.title}
          {subpage.hidden && <> <HiddenTag /></>}
          {subpage.internal && <> <HiddenTag label="internal"/></>}
        </h2>
        <div className="settings-description mono">{subpage.description}</div>
        {saved && <span className="settings-saved mono">Saved</span>}
        
        {stored.restart && <RestartAction state={stored.restart} onlyWhenPending/>}
        <button className="btn btn-primary" onClick={save} disabled={!dirty || saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
      </div>

      <ErrorPanel error={failure}/>

      {pending.target && (<UnsavedChanges saving={saving} onStay={pending.stay} onDiscard={pending.discard} onSave={async () => {
                if (await save())
                    pending.proceed();
            }}/>)}

      {incrustada && (<EmbeddedLyricsExisting setting={incrustada} onClose={cerrarIncrustada}/>)}

      
      {subpage.key === 'lidarr' && <LidarrIntro />}
      {subpage.key === 'connect' && (<ConnectPage key={guardados} settings={current} onChange={change}/>)}
      
      {subpage.key === 'library' && (<>
          <OwnFoldersIntro />
          <RootFolders key={`propias-${guardados}`} part="own" ownFolders={form.borrador[PROPIAS] as string[] | undefined} onOwnFolders={(carpetas) => change(PROPIAS, carpetas)} onOwnPending={setPendientes}/>
        </>)}

      
      {subpage.sections
            .filter((section) => section.rows.some(visible))
            .map((section) => (<div className="card" key={section.title}>
          <div className="card-head label">{section.title}</div>
          {section.rows.filter(visible).map((row) => (<Field key={row.key || row.label} row={row} value={row.key ? current[row.key] : undefined} onChange={change} onReload={settings.reload} values={current}/>))}
        </div>))}

      {subpage.key === 'lidarr' && (<LidarrPage key={guardados} settings={current} onChange={change} destinations={destinos} onDestination={(id, ruta) => {
                const siguientes = conDestino(destinos, id, ruta);
                if (siguientes)
                    change(DESTINOS, siguientes);
                else
                    descartar((clave) => clave === DESTINOS);
            }}/>)}
    </>);
}
