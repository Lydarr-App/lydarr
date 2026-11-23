import { createContext, use } from 'react';
export const RecycleBinContext = createContext(true);
export function useRecycleBin(): boolean {
    return use(RecycleBinContext);
}
