import { ClientError, requestJson } from "./http.js";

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

    async library(path, options = {}) {
        const accountId = this.account?.id;
        if (!accountId) throw new ClientError("Sign in to continue.", "authentication_required");
        try {
            // Detect a different account signed in using another tab before sending a draft.
            await this.bootstrap();
            const token = this.token;
            const { payload: current } = await requestJson(base + "/me");
            if (current.id !== accountId) {
                throw new ClientError("The signed-in account changed. Sign in again here.", "authentication_required");
            }
            const response = await requestJson(path, {
                ...options, headers: { "X-CSRF-Token": token },
            });
            if (this.account?.id !== accountId) {
                throw new ClientError("Your account changed during the request.", "authentication_required");
            }
            return response;
        } catch (error) {
            if (error.code === "authentication_required" && this.account?.id === accountId) {
                this.token = null;
                this.setAccount(null, "expired");
            }
            throw error;
        }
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

    async logout() {
        try {
            await this.mutate(base + "/logout", { method: "POST" });
        } catch (error) {
            if (error.code !== "authentication_required") throw error;
        }
        this.token = null;
        this.setAccount(null, "signed_out");
    }

    async changePassword(body) {
        try {
            const { payload } = await this.mutate(base + "/password", { method: "PUT", body });
            this.token = payload.csrf_token;
        } catch (error) {
            if (error.code === "authentication_required") {
                this.token = null;
                this.setAccount(null, "expired");
            }
            throw error;
        }
    }
}

export const auth = new AuthAdapter();
