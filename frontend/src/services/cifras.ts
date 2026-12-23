export function formatCount(n: number): string {
    return n.toLocaleString('en-US');
}
export function countOf(n: number, una: string, varias = `${una}s`): string {
    return `${formatCount(n)} ${n === 1 ? una : varias}`;
}
