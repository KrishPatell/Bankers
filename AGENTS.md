# Bankers Vascular project context

When the active workspace is `Bankers-main` or contains the Bankers Vascular
website, read the repository-root `claude.md` completely before answering a
request or making changes. Treat it as the authoritative project knowledge
base for site content, architecture, CMS data, URLs, styling, forms, SEO,
builds, and deployment.

Do not apply Bankers Vascular instructions to unrelated workspaces. Do not
edit generated `dist/` output; follow the repository guidance in `claude.md`.

Use only the non-www Bankers Vascular domain in all user-facing links, CMS
content, metadata, canonical URLs, redirects, and generated output:
`https://bankersvascular.com/...`. Never introduce or present
`https://www.bankersvascular.com/...`.

## Bankers Vascular Git remote

For every Bankers Vascular change, use `https://github.com/KrishPatell/Bankers/`
as the canonical remote and push completed, verified changes to its `main`
branch. Do not push Bankers changes to any other remote unless the user
explicitly changes this instruction.

## Permanent user instructions

For every task on bankersvascular.com:

1. Make only the changes explicitly requested.
2. Never add, remove, redesign, or modify anything without explicit permission.
3. Do not automatically add navigation items, buttons, sections, links, content,
   images, or features.
4. Do not make unrelated SEO, UI/UX, CSS, layout, or functionality changes.
5. Report any additional improvement or issue separately and wait for approval
   before implementing it.
6. Before editing, review the existing implementation and identify the minimum
   required changes.
7. Never overwrite or revert previously approved work.
8. Never push or deploy unapproved changes.

For the current YouTube navigation task, only remove the YouTube item from the
shared desktop and mobile header/navigation. Preserve YouTube videos, embeds,
conference livestreams, footer/social links, and other YouTube links. Do not
modify BnG Con 2026 content, images, or design.
