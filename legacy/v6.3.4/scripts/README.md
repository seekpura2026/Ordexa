# Scripts

## Release

```bash
python3 -I scripts/build_release.py
```

Builds `dist/engineering-delivery-v<SKILL_VERSION>.zip`, its `.sha256`, and
`dist/RELEASE_MANIFEST.json`. The archive contains runtime files only:
`docs/` (history) and `dist/` are excluded.

## Git sync

- Remote: `https://github.com/seekpura2026/EngForge.git`; authenticate through the configured Git credential helper (`git config credential.helper`); no token in `.git/config`.
- Commit + push after an upgrade:

```bash
scripts/autosync.sh "feat: ..."
```

- The script stages everything, commits only if there is a change, then pushes `HEAD:main`.
- Repository layout: runtime at root (`SKILL.md`, `references/`, `templates/`, `scripts/`); history under `docs/`; artifacts under `dist/`.
