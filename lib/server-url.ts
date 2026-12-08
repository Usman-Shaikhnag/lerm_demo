/** Turning what someone types as the server address into the URL the app talks to. */

const PROBE_TIMEOUT_MS = 6000;

const hasScheme = (text: string) => /^https?:\/\//i.test(text);
const trimSlashes = (url: string) => url.replace(/\/+$/, '');

/** Does an Odoo server answer at `base`? Any HTTP answer counts: some servers turn off the
 *  database list and answer it with an error, which still proves the address works. */
async function answers(base: string): Promise<boolean> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
    try {
        await fetch(`${base}/web/database/list`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'ngrok-skip-browser-warning': 'true' },
            body: JSON.stringify({ jsonrpc: '2.0', params: {} }),
            signal: controller.signal,
        });
        return true;
    } catch {
        return false;
    } finally {
        clearTimeout(timer);
    }
}

/**
 * The server URL for an address as typed. With `http://` or `https://` given, that is used.
 * Without one, `https://` is tried first and `http://` if it doesn't answer; with neither
 * answering, `https://` is returned so the error the user sees is about the secure address.
 */
export async function resolveServerUrl(typed: string): Promise<string> {
    const text = trimSlashes(typed.trim());
    if (!text || hasScheme(text)) return text;
    const secure = `https://${text}`;
    if (await answers(secure)) return secure;
    const plain = `http://${text}`;
    if (await answers(plain)) return plain;
    return secure;
}
