// Typed client for the backend (same origin; /api is proxied to FastAPI by
// src/app/api/[...path]/route.ts). Errors come back as `{ detail: string }`.

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
  get isUnauthorized() {
    return this.status === 401;
  }
  get isForbidden() {
    return this.status === 403;
  }
}

const FRIENDLY: Record<number, string> = {
  0: "The server cannot be reached. Check your connection and try again.",
  403: "You do not have permission to do this.",
  404: "This item no longer exists.",
  413: "The file is too large.",
  429: "Too many attempts. Wait a moment and try again.",
  500: "Something went wrong on the server. Try again in a moment.",
  502: "The server is not reachable. Try again in a moment.",
};

async function errorFrom(res: Response): Promise<ApiError> {
  let message = FRIENDLY[res.status] ?? `Something went wrong (${res.status}).`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") message = body.detail;
    else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join(" ");
  } catch {
    /* keep the friendly message */
  }
  return new ApiError(message, res.status);
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(FRIENDLY[0], 0);
  }
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
    window.dispatchEvent(new CustomEvent("session-expired"));
  }
  if (!res.ok) throw await errorFrom(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  delete: (path: string) => request<void>(path, { method: "DELETE" }),
};

/**
 * Multipart upload with real progress (fetch cannot report upload progress, XHR can).
 * `onProgress` receives the fraction of bytes sent, from 0 to 1.
 */
export function upload<T>(path: string, field: string, files: File[], onProgress?: (fraction: number) => void) {
  return new Promise<T>((resolve, reject) => {
    const form = new FormData();
    for (const f of files) form.append(field, f);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api${path}`);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = async () => {
      const res = new Response(xhr.responseText, { status: xhr.status });
      if (xhr.status >= 200 && xhr.status < 300) resolve(JSON.parse(xhr.responseText || "null") as T);
      else reject(await errorFrom(res));
    };
    xhr.onerror = () => reject(new ApiError(FRIENDLY[0], 0));
    xhr.send(form);
  });
}

export const fileUrl = (path: string) => `/api${path}`;

export function errorMessage(e: unknown) {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}
