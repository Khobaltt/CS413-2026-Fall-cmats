export class ClientError extends Error {
    constructor(message, code, details = {}) {
        super(message);
        this.code = code;
        this.details = details;
    }
}

export async function requestJson(path, { method = "GET", body, tag, headers: extra, credentials = "same-origin" } = {}) {
    const headers = { Accept: "application/json", ...extra };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (tag !== undefined) headers["If-Match"] = tag;
    let response;
    try {
        response = await fetch(path, {
            method, headers, credentials, body: body === undefined ? undefined : JSON.stringify(body),
            cache: "no-store", signal: AbortSignal.timeout(6000),
        });
    } catch {
        throw new ClientError("The request failed or timed out. Check the service and try again.", "network");
    }
    if (response.status === 204) return {};
    let payload;
    try {
        payload = await response.json();
    } catch {
        throw new ClientError("The server response was incomplete or invalid.", "invalid_response");
    }
    if (!response.ok) {
        const error = payload?.error;
        throw new ClientError(error?.message ?? `HTTP ${response.status}`, error?.code, error);
    }
    return { payload, tag: response.headers.get("ETag") };
}

