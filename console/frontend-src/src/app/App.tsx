import { api } from "../api/client";
import { t, useLang } from "../i18n";
import { LoginPage } from "../components/auth/LoginPage";
import { ConsoleApp } from "./ConsoleApp";
import { useAuth } from "./useAuth";

/** Root: waits for the auth check, shows sign-in when required, otherwise the console. */
export function App() {
  useLang(); // re-render the whole tree when the language changes
  const { auth, logout } = useAuth();
  if (!auth.loaded) return <div role="status" className="flex min-h-dvh items-center justify-center text-sm text-muted-foreground">{t("콘솔을 준비하는 중…")}</div>;
  if (auth.enabled && !auth.authenticated) return <LoginPage providers={auth.providers} notice={auth.notice} onLogin={api.login} />;
  return <ConsoleApp user={auth.enabled ? auth.user : null} onLogout={auth.enabled ? logout : undefined} />;
}
