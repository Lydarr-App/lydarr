import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { Settings } from '../api/types';
const CACHE_KEY = 'lydarr.accent';
const DEFAULT: Accent = 'turquoise';
type Accent = 'turquoise' | 'coral';
function cached(): Accent {
    const stored = localStorage.getItem(CACHE_KEY);
    return stored === 'coral' || stored === 'turquoise' ? stored : DEFAULT;
}
export function useAccent(): Accent {
    const [accent, setAccent] = useState<Accent>(cached);
    useEffect(() => {
        api
            .get<Settings>('/api/v1/settings')
            .then((settings) => {
            const value: Accent = settings.accent === 'coral' ? 'coral' : DEFAULT;
            setAccent(value);
            localStorage.setItem(CACHE_KEY, value);
        })
            .catch(() => {
        });
    }, []);
    return accent;
}
