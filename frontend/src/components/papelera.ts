import { formatCount } from '../services/cifras';
export function goesAway(papelera: boolean): string {
    return papelera ? 'goes to the recycle bin' : 'is deleted for good';
}
export function goAway(papelera: boolean): string {
    return papelera ? 'go to the recycle bin' : 'are deleted for good';
}
export function wentAway(papelera: boolean): string {
    return papelera ? 'is in the recycle bin' : 'was deleted for good';
}
export function turnOffWarning(estado: {
    files: number;
    folders: number;
    bins?: string[];
}): string {
    const desdeAhora = 'From now on, what Lydarr removes is deleted for good.';
    const { files, folders } = estado;
    if (!files && !folders)
        return `${desdeAhora} The recycle bin is empty.`;
    const partes = [
        files ? `${formatCount(files)} file${files === 1 ? '' : 's'}` : '',
        folders ? `${formatCount(folders)} folder${folders === 1 ? '' : 's'}` : '',
    ].filter(Boolean);
    const verbo = files + folders === 1 ? 'is' : 'are';
    const donde = estado.bins?.length ? ` (${estado.bins.join(', ')})` : '';
    return `${desdeAhora} The ${partes.join(' and ')} in the recycle bin${donde} ${verbo} deleted now.`;
}
