import { auth } from "./auth.js";

const register = location.pathname === "/register";
const form = document.getElementById("account-form");
const feedback = document.getElementById("account-feedback");
const submit = form.querySelector("button");
document.getElementById("account-title").textContent = register ? "Register" : "Sign in";
submit.textContent = register ? "Register" : "Sign in";
form.elements.password.autocomplete = register ? "new-password" : "current-password";
document.getElementById("registration-note").hidden = !register;
document.getElementById(register ? "register-link" : "signin-link").hidden = true;

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    feedback.textContent = "";
    try {
        const body = Object.fromEntries(new FormData(form));
        if (register) {
            feedback.textContent = await auth.register(body);
            form.elements.password.value = "";
        } else {
            await auth.login(body);
            if (auth.account) location.assign("/");
            else feedback.textContent = "Sign-in expired. Please try again.";
        }
    } catch (error) {
        feedback.textContent = error.message;
    } finally {
        submit.disabled = false;
    }
});
