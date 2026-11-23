export function enTabla<T>(tabla: Readonly<Record<string, T>>, clave: string | null | undefined): T | undefined {
    return clave != null && Object.hasOwn(tabla, clave) ? tabla[clave] : undefined;
}
