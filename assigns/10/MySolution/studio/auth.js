import { requestJson } from "./http.js";

const base = "/api/v1/auth";

class AuthAdapter extends EventTarget {
    account = null;
    token = null;

    setAccount(account, reason) {
        this.account = account;
        this.dispatchEvent(new CustomEvent("account", { detail: { account, reason } }));
    }

    async bootstrap() {
        const { payload } = await requestJson(base + "/csrf", {
            headers: { "X-CSRF-Bootstrap": "1" },
        });
        this.token = payload.csrf_token;
    }

    async status() {
        try {
            const { payload } = await requestJson(base + "/me");
            this.setAccount(payload, "ready");
        } catch (error) {
            if (error.code !== "authentication_required") throw error;
            this.setAccount(null, "expired");
        }
    }

    async mutate(path, options) {
        // Refresh on write so a restored tab or an expired token works without reloading.
        await this.bootstrap();
        return requestJson(path, {
            ...options, headers: { "X-CSRF-Token": this.token },
        });
    }

    async login(body) {
        const { payload } = await this.mutate(base + "/login", { method: "POST", body });
        this.token = payload.csrf_token;
        await this.status();
    }

    async register(body) {
        const { payload } = await this.mutate(base + "/register", { method: "POST", body });
        return payload.message;
    }

}

export const auth = new AuthAdapter();
