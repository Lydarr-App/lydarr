export const CLAVES_CONFIG_XML: readonly string[] = [
    'port',
    'bind_address',
    'url_base',
    'api_key',
    'instance_name',
    'log_level',
    'auth_method',
    'local_networks',
    'trusted_hosts',
];
export function enConfigXml(clave: string): boolean {
    return CLAVES_CONFIG_XML.includes(clave);
}
