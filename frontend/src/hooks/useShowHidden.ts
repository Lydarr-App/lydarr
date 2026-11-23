import { createContext, use } from 'react';
export const ShowHiddenContext = createContext(false);
export function useShowHidden(): boolean {
    return use(ShowHiddenContext);
}
