export async function copyText(value: string): Promise<boolean> {
    if (navigator.clipboard?.writeText) {
        try {
            await navigator.clipboard.writeText(value);
            return true;
        }
        catch {
        }
    }
    try {
        const campo = document.createElement('textarea');
        campo.value = value;
        campo.setAttribute('readonly', '');
        campo.style.position = 'fixed';
        campo.style.top = '-1000px';
        document.body.appendChild(campo);
        campo.select();
        const listo = document.execCommand('copy');
        document.body.removeChild(campo);
        return listo;
    }
    catch {
        return false;
    }
}
