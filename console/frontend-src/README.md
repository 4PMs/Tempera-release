# Frontend structure

`src/` is organized by responsibility:

- `app/`: application shell, route state, and cross-page orchestration
- `api/`: backend client and API contract tests
- `components/<feature>/`: feature pages, components, feature hooks, and focused tests
- `components/ui/`: shared presentational primitives only
- `constants/`, `i18n/`, `lib/`, `styles/`, `types/`, `utils/`: cross-feature code
- `scripts/`: developer commands that coordinate multiple files or tools

Keep feature-specific helpers next to their feature. Move code into a shared
folder only when it has more than one real consumer.
