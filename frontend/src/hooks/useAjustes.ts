import { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, type Query } from '../api/hooks';
import type { HostConfig, Settings } from '../api/types';
type AjustesYHost = Settings & HostConfig;
export function useAjustes(): Query<AjustesYHost> {
    const ajustes = useQuery<Settings>('/api/v1/settings');
    const host = useQuery<HostConfig>('/api/v1/config/host');
    const listos = !ajustes.loading && !host.loading;
    const [par, setPar] = useState<[
        Settings | null,
        HostConfig | null
    ]>([null, null]);
    useEffect(() => {
        if (listos)
            setPar([ajustes.data, host.data]);
    }, [listos, ajustes.data, host.data]);
    const data = useMemo(() => (par[0] && par[1] ? ({ ...par[0], ...par[1] } as AjustesYHost) : null), [par]);
    const releerAjustes = ajustes.reload;
    const releerHost = host.reload;
    const reload = useCallback(() => {
        releerAjustes();
        releerHost();
    }, [releerAjustes, releerHost]);
    return {
        data,
        loading: ajustes.loading || host.loading,
        error: ajustes.error ?? host.error,
        reload,
    };
}
