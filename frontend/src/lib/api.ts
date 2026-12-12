/* The HTTP client. Every call goes to the local FastAPI server - there is no
 * pywebview bridge in this app, on purpose: the same page runs in a browser
 * against `--no-window`, and every window is just another tab of it. */

const PARAMS = new URLSearchParams(location.search);

/** Which window this is: `main`, or `p12` for project 12 in a window of its
 *  own (`p0` is General). Sent with every request so a file dialog opens
 *  over the window that asked. */
export const WINDOW_KEY = PARAMS.get('w') || 'main';

/** The place a project window stays on, or null in the main window. */
export const FOCUS_PID: number | null = PARAMS.has('project') ? (Number(PARAMS.get('project')) || 0) : null;

export const URL_PARAMS = PARAMS;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** The waits before asking again for something that could not be fetched. */
const AGAIN = [150, 400, 1000, 2000];

/** One request, to its whole answer. The server is on this machine, but the
 *  browser still drops what it is doing when the network changes - Wi-Fi or
 *  a VPN coming up after a sleep - and says only "Failed to fetch". Reading
 *  again is safe, so a GET is tried a few times; anything that writes is
 *  not: it may have arrived. */
async function ask(path: string, init: RequestInit): Promise<{ response: Response; text: string }> {
  for (let n = 0; ; n++) {
    try {
      const response = await fetch(path, init);
      return { response, text: await response.text() };
    } catch {
      if (init.method !== 'GET') {
        throw new ApiError('Sijil could not finish that: the connection was interrupted. Check it, then try again.', 0);
      }
      if (n >= AGAIN.length) throw new ApiError('Sijil is not answering. Try again in a moment.', 0);
      await new Promise(r => setTimeout(r, AGAIN[n]));
    }
  }
}

async function api<T = any>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const { response, text } = await ask(path, {
    method: options.method || 'GET',
    headers: {
      'X-Sijil-Window': WINDOW_KEY,
      ...(options.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!response.ok) {
    // The server writes `detail` for the user, in plain language - it is
    // shown as it is. A 409 is a question for the user, not a failure: the
    // caller reads `status`.
    throw new ApiError(data?.detail || `${response.status} ${response.statusText}`, response.status);
  }
  return data as T;
}

export const GET = <T = any>(path: string) => api<T>(path);
export const POST = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: 'POST', body });
export const PATCH = <T = any>(path: string, body: unknown) => api<T>(path, { method: 'PATCH', body });
export const DELETE = <T = any>(path: string) => api<T>(path, { method: 'DELETE' });

/** A query string from an object, leaving out empty values. */
export function qs(params: Record<string, unknown>): string {
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '' || value === false) continue;
    out.set(key, value === true ? '1' : String(value));
  }
  const s = out.toString();
  return s ? `?${s}` : '';
}
