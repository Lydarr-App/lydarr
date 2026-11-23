import { useCallback, useEffect, useState } from 'react';
const STORAGE_KEY = 'lydarr.sidebarCollapsed';
export function useCollapsed(): [
    boolean,
    () => void
] {
    const [collapsed, setCollapsed] = useState(() => localStorage.getItem(STORAGE_KEY) === '1');
    useEffect(() => {
        localStorage.setItem(STORAGE_KEY, collapsed ? '1' : '0');
    }, [collapsed]);
    return [collapsed, useCallback(() => setCollapsed((value) => !value), [])];
}
