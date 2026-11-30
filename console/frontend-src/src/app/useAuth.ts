import { useEffect, useState } from "react";
import { api, AUTH_EXPIRED_EVENT } from "../api/client";
import type { AuthProvider } from "../components/auth/LoginPage";
import { applySavedTheme } from "./useTheme";

export type AuthUser = { name: string; email: string; provider?: string };
export type AuthState = { loaded: boolean; enabled: boolean; authenticated: boolean; user: AuthUser | null; providers: AuthProvider[]; notice: string };

// Read once at load: StrictMode runs effects twice, so consuming the query
// parameter inside an effect would drop the message on the second run.
const INITIAL_AUTH_NOTICE = (() => {
  const params = new URLSearchParams(window.location.search);
  const notice = params.get("auth_error") ?? "";
  if (notice) {
    params.delete("auth_error");
    const query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? `?${query}` : "") + window.location.hash);
  }
  return notice;
})();

/** Sign-in state. When the backend has auth turned off, the console opens straight away. */
export function useAuth() {
  const [auth, setAuth] = useState<AuthState>({ loaded: false, enabled: false, authenticated: false, user: null, providers: [], notice: "" });
  useEffect(() => {
    // Honour the saved theme on the login screen too (the console re-applies it later).
    applySavedTheme();
    api.getAuth()
      .then((value) => setAuth({ loaded: true, enabled: Boolean(value.enabled), authenticated: Boolean(value.authenticated), user: value.user ?? null, providers: value.providers ?? [], notice: INITIAL_AUTH_NOTICE }))
      .catch(() => setAuth((current) => ({ ...current, loaded: true })));
  }, []);
  useEffect(() => {
    // Any API call that comes back 401 means the session expired: go back to sign-in.
    const onExpired = () => setAuth((current) => (current.enabled && current.authenticated ? { ...current, authenticated: false, user: null, notice: "expired" } : current));
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
  }, []);
  const logout = () => {
    api.logout().finally(() => setAuth((current) => ({ ...current, authenticated: false, user: null, notice: "" })));
  };
  return { auth, logout };
}
