import { createContext, use } from 'react';
export const ConfiguredContext = createContext(true);
export function useConfigured(): boolean {
    return use(ConfiguredContext);
}
