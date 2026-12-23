import { useEffect } from 'react';
import { api } from '../api/client';
import type { Settings } from '../api/types';
const CACHE_KEY = 'lydarr.accent';
const DEFAULT: Accent = 'turquoise';
type Accent = Settings['accent'];
function cached(): Accent {
    const stored = localStorage.getItem(CACHE_KEY);
    return stored === 'coral' || stored === 'turquoise' ? stored : DEFAULT;
}
export function applyAccent(accent: unknown, persist = false): void {
    if (accent !== 'coral' && accent !== 'turquoise')
        return;
    document.documentElement.dataset.accent = accent;
    if (persist)
        localStorage.setItem(CACHE_KEY, accent);
}
export function useAccent(authenticated: boolean): void {
    useEffect(() => {
        applyAccent(cached());
    }, []);
    useEffect(() => {
        if (!authenticated)
            return;
        let vivo = true;
        api
            .get<Settings>('/api/v1/settings')
            .then((settings) => {
            if (vivo)
                applyAccent(settings.accent === 'coral' ? 'coral' : DEFAULT, true);
        })
            .catch(() => {
        });
        return () => {
            vivo = false;
        };
    }, [authenticated]);
}
