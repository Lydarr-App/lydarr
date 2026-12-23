import { execSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';
function buildStamp(tz: string) {
    const stamp = new Intl.DateTimeFormat('sv-SE', {
        timeZone: tz,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    })
        .format(new Date())
        .replace(/[- :]/g, '');
    const build = `${stamp.slice(0, 4)}.${stamp.slice(4, 6)}.${stamp.slice(6, 8)}.${stamp.slice(8, 12)}`;
    let sha = '';
    let tag = '';
    try {
        sha = execSync('git rev-parse --short=7 HEAD', { encoding: 'utf8' }).trim();
        tag = execSync('git describe --tags --exact-match HEAD 2>/dev/null || true', {
            encoding: 'utf8',
        }).trim();
    }
    catch {
    }
    let version = '';
    try {
        const source = readFileSync('../backend/app/__init__.py', 'utf8');
        version = /__version__ = "([^"]+)"/.exec(source)?.[1] ?? '';
    }
    catch {
        version = '';
    }
    return { build, sha, tag, version };
}
export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, process.cwd(), '');
    const apiPort = env.PORT ?? '8585';
    const apiHost = env.DEV_API_HOST ?? '127.0.0.1';
    const stamp = buildStamp(env.TZ || process.env.TZ || Intl.DateTimeFormat().resolvedOptions().timeZone);
    return {
        define: {
            __UI_BUILD__: JSON.stringify(env.LYDARR_VERSION_BUILD || stamp.build),
            __UI_SHA__: JSON.stringify(env.LYDARR_GIT_SHA || stamp.sha),
            __UI_TAG__: JSON.stringify(env.LYDARR_VERSION_TAG || stamp.tag),
            __UI_VERSION__: JSON.stringify(stamp.version),
        },
        base: './',
        plugins: [react()],
        server: {
            port: Number(env.DEV_PORT ?? 5173),
            host: true,
            proxy: {
                '/api': {
                    target: `http://${apiHost}:${apiPort}`,
                    changeOrigin: true,
                },
            },
        },
        test: {
            environment: 'happy-dom',
            globals: true,
            include: ['src/**/*.test.{ts,tsx}'],
            setupFiles: ['src/test/sinRed.ts', 'src/test/esperas.ts'],
            restoreMocks: true,
        },
        build: {
            outDir: 'dist',
            sourcemap: true,
        },
    };
});
