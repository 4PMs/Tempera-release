import { useState } from "react";
import { CircleAlert, Loader2, ShieldCheck } from "@/components/ui/icons";
import { Button } from "@/components/ui/button";
import { msg, t } from "@/i18n";
import { LanguageSwitch } from "@/components/layout/LanguageSwitch";

export type AuthProvider = { id: string; label: string };

const NOTICES: Record<string, string> = {
  denied: msg("이 계정은 콘솔 접근이 허용되지 않았습니다. 관리자에게 문의하세요."),
  failed: msg("로그인을 확인하지 못했습니다. 다시 시도해 주세요."),
  expired: msg("세션이 만료되었습니다. 다시 로그인해 주세요."),
};

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.27c0-.85-.08-1.67-.22-2.45H12v4.64h6.46a5.52 5.52 0 0 1-2.4 3.62v3h3.88c2.27-2.09 3.56-5.17 3.56-8.81Z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.96-1.07 7.94-2.91l-3.88-3a7.2 7.2 0 0 1-10.7-3.78H1.35v3.1A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.36 14.31a7.2 7.2 0 0 1 0-4.62v-3.1H1.35a12 12 0 0 0 0 10.82l4-3.1Z" />
      <path fill="#EA4335" d="M12 4.77c1.76 0 3.34.6 4.58 1.8l3.43-3.43A11.5 11.5 0 0 0 12 0 12 12 0 0 0 1.35 6.59l4 3.1A7.15 7.15 0 0 1 12 4.77Z" />
    </svg>
  );
}

function GitHubIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden="true">
      <path d="M12 .3a12 12 0 0 0-3.8 23.38c.6.12.83-.26.83-.57v-2c-3.34.72-4.04-1.6-4.04-1.6-.55-1.4-1.34-1.76-1.34-1.76-1.08-.74.09-.73.09-.73 1.2.09 1.83 1.24 1.83 1.24 1.07 1.83 2.8 1.3 3.49 1 .1-.78.42-1.3.76-1.6-2.67-.3-5.47-1.33-5.47-5.93 0-1.31.47-2.38 1.24-3.22-.14-.3-.54-1.52.1-3.18 0 0 1-.32 3.3 1.23a11.5 11.5 0 0 1 6 0c2.28-1.55 3.29-1.23 3.29-1.23.64 1.66.24 2.88.12 3.18a4.65 4.65 0 0 1 1.23 3.22c0 4.61-2.8 5.63-5.48 5.92.42.36.81 1.1.81 2.22v3.29c0 .32.22.7.83.58A12 12 0 0 0 12 .3" />
    </svg>
  );
}

function ProviderIcon({ id }: { id: string }) {
  if (id === "google") return <GoogleIcon />;
  if (id === "github") return <GitHubIcon />;
  return <ShieldCheck className="size-4" />;
}

// Faint grid fading out from the centre, as in the reference dashboards' auth panels.
const GRID_STYLE = {
  backgroundImage:
    "linear-gradient(to right, rgb(255 255 255 / 0.06) 1px, transparent 1px), linear-gradient(to bottom, rgb(255 255 255 / 0.06) 1px, transparent 1px)",
  backgroundSize: "44px 44px",
  maskImage: "radial-gradient(ellipse 70% 60% at 50% 45%, black 20%, transparent 75%)",
  WebkitMaskImage: "radial-gradient(ellipse 70% 60% at 50% 45%, black 20%, transparent 75%)",
} as const;

type Props = {
  providers: AuthProvider[];
  notice?: string;
  onLogin: (providerId: string) => void;
};

export function LoginPage({ providers, notice, onLogin }: Props) {
  const [pending, setPending] = useState("");
  const message = notice ? t(NOTICES[notice] ?? NOTICES.failed) : "";
  const start = (id: string) => {
    setPending(id);
    onLogin(id);
  };
  return (
    <div role="main" className="grid min-h-dvh w-full bg-background lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <aside className="relative hidden flex-col overflow-hidden bg-zinc-950 p-10 text-zinc-50 lg:flex">
        <div aria-hidden="true" className="absolute inset-0" style={GRID_STYLE} />
        <div aria-hidden="true" className="absolute -top-40 left-1/2 size-[520px] -translate-x-1/2 rounded-full bg-primary/25 blur-[120px]" />
        <img src="/logo-header-dark.png" alt="Tempera" className="relative z-10 h-8 w-fit object-contain" />
      </aside>

      <section className="relative flex flex-col items-center justify-center px-6 py-16">
        <LanguageSwitch className="absolute right-4 top-4" />
        <div className="w-full max-w-[350px] space-y-8">
          <img src="/logo-header.png" alt="Tempera" className="mx-auto block h-8 object-contain lg:hidden dark:hidden" />
          <img src="/logo-header-dark.png" alt="Tempera" className="mx-auto hidden h-8 object-contain dark:block dark:lg:hidden" />
          <div className="space-y-2 text-center">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">{t("Tempera Console에 로그인")}</h1>
            <p className="m-0 text-sm text-muted-foreground">{t("허용된 계정으로 계속하세요.")}</p>
          </div>

          {message && (
            <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-destructive/30 bg-destructive/5 px-3.5 py-3 text-sm text-destructive">
              <CircleAlert className="mt-0.5 size-4 shrink-0" />
              <p className="m-0 break-keep leading-snug">{message}</p>
            </div>
          )}

          {providers.length === 0 ? (
            <p className="text-center text-sm text-muted-foreground">{t("사용 가능한 로그인 방식이 없습니다.")}</p>
          ) : (
            <div className="grid gap-3">
              {providers.map((provider) => (
                <Button
                  key={provider.id}
                  type="button"
                  variant="outline"
                  className="h-10 w-full gap-2.5 font-medium"
                  disabled={Boolean(pending)}
                  onClick={() => start(provider.id)}
                >
                  {pending === provider.id ? <Loader2 className="size-4 animate-spin" /> : <ProviderIcon id={provider.id} />}
                  {provider.id === "oidc" ? t("{label}로 로그인", { label: provider.label }) : t("{label}로 계속하기", { label: provider.label })}
                </Button>
              ))}
            </div>
          )}
        </div>
        <p className="absolute inset-x-0 bottom-6 text-center text-xs text-muted-foreground">
          {t("© {year} Tempera · 관리자가 허용한 계정만 접근할 수 있습니다", { year: new Date().getFullYear() })}
        </p>
      </section>
    </div>
  );
}
