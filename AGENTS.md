# Repository instructions

- Remote: `origin` = `https://github.com/seekpura2026/EngForge.git`; branch `main`.
- Authentication: the configured Git credential helper (`git config credential.helper`); no token in `.git/config`.
- Layout: runtime = `SKILL.md`, `references/`, `templates/`, `scripts/`, `SKILL_VERSION.json`, `SKILL_VERIFY.json`, `CHANGELOG.md`; history = `docs/`; artifacts = `dist/`. `docs/` and `dist/` are excluded from the release zip and from `skill_tree_sha256`.
- After any skill change, run the regression first, then commit and push:

```bash
python3 -I templates/package/checks/build_manifest.py --root templates/package
python3 -I templates/package/checks/verify_skill.py
python3 -I templates/package/checks/fixtures/run_fixtures.py
python3 -I templates/package/checks/verify_spec_coverage.py --strict
scripts/autosync.sh "feat: <summary>"
```

- Release: bump `SKILL_VERSION.json`, regenerate `templates/package/MANIFEST.sha256`
  when template files changed, run `python3 -I scripts/build_release.py`, verify the
  extracted zip, then commit and push. `docs/` never enters the zip.

- Do not commit `__pycache__`, secrets, downloaded attachments, or generated test packages.
- Keep the 948-line `references/spec.md` as the adopted v1.1 snapshot; do not edit the normative text without the spec owner's decision.
- `SKILL_VERIFY.json` is generated evidence; regenerate it after changes, do not hand-edit.
