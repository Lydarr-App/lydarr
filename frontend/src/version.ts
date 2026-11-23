declare const __UI_BUILD__: string;
declare const __UI_SHA__: string;
declare const __UI_TAG__: string;
declare const __UI_VERSION__: string;
export const UI_BUILD = __UI_BUILD__;
const UI_SHA = __UI_SHA__;
const UI_TAG = __UI_TAG__;
export const UI_VERSION = __UI_VERSION__;
export function stampText(version: string, build: string, sha: string, tag?: string): string {
    const label = tag || (version ? `v${version}` : '');
    const tail = [label, sha].filter(Boolean).join(' - ');
    return [build, tail].filter(Boolean).join(' / ') || 'unknown build';
}
export function uiStamp(): string {
    return stampText(UI_VERSION, UI_BUILD, UI_SHA, UI_TAG);
}
