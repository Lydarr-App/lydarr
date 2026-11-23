import { enTabla } from '../services/tabla.ts';
const RECHAZOS: Record<string, string> = {
    name_taken: 'Your collection already has a file with that name. Rename one of them first.',
    already_there: 'That file is already in that folder.',
    cataloged: 'That file is in the Lidarr catalogue. Remove it from Lidarr instead.',
    not_in_collection: 'That file is not in your collection.',
    lidarr_manages_it: 'Lidarr has that file in its catalogue, so it is Lidarr\'s to move. Delete it there and let Lidarr re-import.',
    outside_library: 'That file is outside every folder Lydarr knows about, so it will not be touched.',
    not_present: 'That file is not on disk right now.',
    not_found: 'That file is no longer in Lydarr.',
    move_failed: 'The file could not be moved. See Logs for the reason.',
    rename_failed: 'The file could not be renamed. The disk may be full or read-only, or the name may ' +
        'not be one this filesystem accepts. See Logs for the reason.',
};
export function refusalText(reason?: string): string {
    return enTabla(RECHAZOS, reason) ?? `Lydarr refused it: ${reason ?? 'no reason given'}`;
}
