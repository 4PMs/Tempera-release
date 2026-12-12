type Profile = { id: number; provider: string; model: string; has_key: boolean };
export type Target = { name: string; base_url?: string | null };

/** The model a quick Run starts with: the active model if its key is set, else any model with a key.
 *
 * No environment is picked here: the composer's placeholder asks for a link, and the first message's link is what
 * the backend binds the draft to (see `_complete_draft_from_message`). Pre-selecting one from storage used to
 * silently win over whatever the operator actually typed, since a draft that already names a target never falls
 * back to reading one out of the message. */
export function quickContext(providers: Profile[], active: { model?: string; has_key?: boolean }) {
  const activeProfile = providers.find((item) => item.model === active.model);
  const picked = (active.has_key && activeProfile) || providers.find((item) => item.has_key) || null;
  return {
    model: picked ? { model: picked.model, provider: picked.provider } : null,
    environment: null as Target | null,
  };
}

/** A draft Run: its target and model are reserved, the agent starts with the first instruction typed on its page. No step cap and no timeout: it goes on until the agent concludes. Its token limit is the operator's choice — left out, it has none. */
export const draftRequest = (model: { model: string; provider: string } | null, environment: Target | null, attack?: { httpTestMode: "read_only" | "active_test"; containerIds: string[] }, tokenLimit?: number) => ({
  ...(model ? { model: model.model, provider: model.provider } : {}),
  ...(environment ? { environment: environment.name, target_url: environment.base_url } : {}),
  target_mode: "managed", run_profile: "assessment", approval_mode: "auto", planner_mode: "single",
  autonomous_unbounded: true, parallel_workers: 4,
  ...(tokenLimit ? { run_token_budget: tokenLimit } : {}),
  ...(attack?.httpTestMode ? { http_test_mode: attack.httpTestMode } : {}),
  ...(attack?.containerIds.length ? { allowed_container_ids: attack.containerIds } : {}),
});
