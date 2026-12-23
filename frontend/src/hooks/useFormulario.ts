import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../api/client';
import { CREDENCIAL_DE, mismaDireccion } from '../services/credenciales';
import { errorText, useAction } from './useAction';
type Valores = Record<string, unknown>;
export function useFormulario({ guardados, releer, }: {
    guardados: Valores | null;
    releer: () => void;
}) {
    const [borrador, setBorrador] = useState<Valores>({});
    const [mandado, setMandado] = useState<Valores | null>(null);
    const [releidoDe, setReleidoDe] = useState<Valores | null>(null);
    const cambio = useCallback((clave: string, valor: unknown) => {
        setBorrador((anterior) => {
            const siguiente = { ...anterior, [clave]: valor };
            const secreto = CREDENCIAL_DE[clave];
            if (secreto && String(guardados?.[secreto] ?? '')) {
                if (!mismaDireccion(valor, guardados?.[clave])) {
                    if (!(secreto in anterior))
                        siguiente[secreto] = '';
                }
                else if (anterior[secreto] === '') {
                    delete siguiente[secreto];
                }
            }
            return siguiente;
        });
    }, [guardados]);
    const sembrar = useCallback((clave: string, valor: unknown) => {
        setBorrador((anterior) => (clave in anterior ? anterior : { ...anterior, [clave]: valor }));
    }, []);
    const guardadas = useCallback((cuales: (clave: string) => boolean) => {
        setMandado((anterior) => ({
            ...(anterior ?? {}),
            ...Object.fromEntries(Object.entries(borrador).filter(([clave]) => cuales(clave))),
        }));
        setReleidoDe(guardados);
        releer();
    }, [borrador, guardados, releer]);
    const descartar = useCallback((cuales: (clave: string) => boolean = () => true) => {
        setBorrador((anterior) => Object.fromEntries(Object.entries(anterior).filter(([clave]) => !cuales(clave))));
    }, []);
    useEffect(() => {
        if (!guardados || mandado === null || guardados === releidoDe)
            return;
        setBorrador((anterior) => Object.fromEntries(Object.entries(anterior).filter(([clave, valor]) => !(clave in mandado) || mandado[clave] !== valor)));
        setMandado(null);
    }, [guardados]);
    return {
        borrador,
        valores: { ...(guardados ?? {}), ...borrador } as Valores,
        dirty: Object.keys(borrador).length > 0,
        cambio,
        sembrar,
        guardadas,
        descartar,
    };
}
export type Veredicto = 'ok' | 'aviso' | 'error';
export function usePrueba<R>({ huella, probar, veredicto, sinRespuesta = 'error', }: {
    huella: string;
    probar: () => Promise<R>;
    veredicto: (resultado: R) => Veredicto;
    sinRespuesta?: Veredicto;
}) {
    const [hecha, setHecha] = useState<{
        huella: string;
        resultado: R | null;
        fallo: string | null;
        veredicto: Veredicto;
    } | null>(null);
    const { run, busy } = useAction<Veredicto>();
    const vigente = hecha !== null && hecha.huella === huella;
    const lanzar = useCallback(async (): Promise<Veredicto> => {
        const resultado = await run(async () => {
            try {
                const respuesta = await probar();
                const v = veredicto(respuesta);
                setHecha({ huella, resultado: respuesta, fallo: null, veredicto: v });
                return v;
            }
            catch (error) {
                const v: Veredicto = error instanceof ApiError && error.status === 422 ? 'error' : sinRespuesta;
                setHecha({ huella, resultado: null, fallo: errorText(error), veredicto: v });
                return v;
            }
        }, 'test');
        return resultado ?? 'error';
    }, [run, probar, veredicto, sinRespuesta, huella]);
    return {
        resultado: vigente ? hecha.resultado : null,
        fallo: vigente ? hecha.fallo : null,
        veredicto: vigente ? hecha.veredicto : null,
        probando: busy,
        probar: lanzar,
    };
}
export type Prueba<R> = ReturnType<typeof usePrueba<R>>;
