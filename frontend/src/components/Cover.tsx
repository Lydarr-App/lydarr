import { useState } from 'react';
import { apiUrl } from '../api/client';
interface CoverImage {
    cover_type: string;
    url: string;
}
interface Props {
    images: unknown;
    prefer: string[];
    name: string;
    size: number;
    className?: string;
}
export function Cover({ images, prefer, name, size, className }: Props) {
    const [failed, setFailed] = useState(false);
    const source = failed ? null : pick(images, prefer);
    if (!source) {
        return (<span className={`cover mono ${className ?? ''}`} style={{ width: size, height: size, fontSize: Math.round(size * 0.29) }} aria-hidden="true">
        {monogram(name)}
      </span>);
    }
    return (<img className={`cover-image ${className ?? ''}`} src={source} width={size} height={size} alt="" loading="lazy" onError={() => setFailed(true)}/>);
}
function pick(images: unknown, prefer: string[]): string | null {
    if (!Array.isArray(images))
        return null;
    for (const type of prefer) {
        const found = (images as CoverImage[]).find((image) => image?.cover_type === type);
        if (found?.url) {
            const relative = found.url.replace(/^\/?MediaCover\//, '');
            return apiUrl(`/api/v1/images/${relative}`);
        }
    }
    return null;
}
function monogram(name: string): string {
    const words = name.split(/\s+/).filter(Boolean);
    if (words.length === 0)
        return '··';
    if (words.length === 1)
        return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
}
