import { useEffect, useRef } from "react";
import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import type { ShellCommand } from "./useRunMonitor";

const RED = "\x1b[31m";
const DIM = "\x1b[2m";
const RESET = "\x1b[0m";

/** xterm wants CRLF; the recorded output carries bare LF. */
const crlf = (text: string) => text.replace(/\r?\n/g, "\r\n");

function transcript(commands: ShellCommand[]) {
  return commands.map((entry) => {
    const lines = [`$ ${entry.command}`];
    if (entry.stdout) lines.push(entry.stdout.replace(/\n$/, ""));
    if (entry.stderr) lines.push(`${RED}${entry.stderr.replace(/\n$/, "")}${RESET}`);
    if (entry.error) lines.push(`${RED}${entry.error}${RESET}`);
    if (entry.exit_code != null && entry.exit_code !== 0) lines.push(`${DIM}[exit ${entry.exit_code}]${RESET}`);
    return crlf(lines.join("\n")) + "\r\n";
  }).join("");
}

/** The commands the agent ran and what they printed, in a real terminal emulator (the terminal tab of a pentagi Flow). Read only. */
export function ShellTerminal({ commands, live }: { commands: ShellCommand[]; live: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const term = useRef<Terminal | undefined>(undefined);
  const text = useRef("");

  useEffect(() => {
    if (!host.current) return undefined;
    const instance = new Terminal({ disableStdin: true, convertEol: false, cursorBlink: false, cursorStyle: "underline", cursorInactiveStyle: "none", fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", fontSize: 12, scrollback: 5000, theme: { background: "#0b0d10", foreground: "#d4d7dc" } });
    const fit = new FitAddon();
    instance.loadAddon(fit);
    instance.open(host.current);
    fit.fit();
    term.current = instance;
    text.current = "";
    const observer = new ResizeObserver(() => { try { fit.fit(); } catch { /* host is hidden */ } });
    observer.observe(host.current);
    return () => { observer.disconnect(); instance.dispose(); term.current = undefined; };
  }, []);

  // The transcript only grows while a Run is live, so write the new tail; start over when it is not a continuation.
  useEffect(() => {
    const instance = term.current;
    if (!instance) return;
    const next = transcript(commands);
    if (next.startsWith(text.current)) instance.write(next.slice(text.current.length));
    else { instance.reset(); instance.write(next); }
    text.current = next;
    if (live) instance.scrollToBottom();
  }, [commands, live]);

  return <div ref={host} className="h-full min-h-64 bg-[#0b0d10] p-2" aria-label="terminal" />;
}
