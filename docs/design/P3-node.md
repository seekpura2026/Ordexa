# P3-Node: Node/npm runtime in the L2 image and node_modules exposure

- Base: `ordexa-p3-node` from `aa84861` (P3-live). Extends the L2 container and the JUnit
  runner so Node/vitest/Playwright projects can run under L2 without a separate JS runtime
  setup. The generic JUnit adapter itself is unchanged (`docs/design/P3-adapters.md`).
- Policy: the L2 base image carries Debian's `nodejs` + `npm`; a commit with both
  `package.json` and `package-lock.json` gets a cached project image that runs
  `npm ci --ignore-scripts --no-audit --no-fund` at build time; checkouts, probes and
  canary directories receive a `node_modules` symlink to the dependencies.

## 1. Base image

- `ordexa/verifier/container.py`: `BASE_APT` adds `nodejs npm` (Debian trixie packages from
  the base distribution; no NodeSource repository or curl/bootstrap script). Existing
  packages stay: `git ca-certificates chromium fonts-liberation`.
- The base Dockerfile sets `ENV PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`, so Node
  Playwright tests can use the system Chromium without downloading Playwright browsers
  (the container is offline and Playwright's browser cache is not provisioned).
- The base image tag is derived from the Dockerfile text (`ordexa-verifier-base:<sha12>`), so
  adding Node changes the tag below and a new `ordexa-verifier-linux install` builds the new
  base image. Existing `tools.json` bases are not migrated and keep working unchanged until
  reinstalled.

## 2. Project image and npm dependencies

- Files still come only from the committed tree through the verifier's hardened git
  (`container._bundle_file`), never from the working tree.
- Node installation is enabled only when **both** `package.json` and `package-lock.json` are
  committed:
  - both must be valid UTF-8, valid JSON objects and at most 8 MiB each (`PACKAGE_CAP`);
  - `package-lock.json` without `package.json` is a project-image build error (`Invalid`,
    reported as an actionable `error` statement, never a pass);
  - `package.json` without `package-lock.json` keeps the old behavior: no Node install and
    no failure (pure Python projects are not blocked); this is a documented limitation.
- `requirements.txt` validation and behavior are unchanged (same PEP 508 line rules; empty
  or comment-only files do not build a project image by themselves).
- `proj_dockerfile(base_image, dns, node=False, requirements=True)`:
  - `node=True`: `WORKDIR /app`, `COPY package.json package-lock.json /app/`, and a
    `RUN --mount=type=bind,from=dnscfg,...` step running
    `npm ci --ignore-scripts --no-audit --no-fund && mkdir -p /app/node_modules`; at the end
    `ENV ORDEXA_NODE_MODULES=/app/node_modules`.
  - `requirements=True`: the existing `COPY requirements.txt` + `pip install` step.
  - Both may be combined (Node step then pip step); Python-only output is unchanged.
- `npm ci` runs at build time with the DNS bind-mount (so registry access works during the
  build) while the test container stays `--network none`. **No npm lifecycle scripts run**
  (`--ignore-scripts`): install is repeatable and untrusted `preinstall`/`postinstall`
  scripts in dependencies never execute; projects needing a postinstall build step must
  commit generated output or run the build from their configured command.
- Image caching: `project_image_name(base_image, requirements_text, lines, node)` returns
  `ordexa-verifier-proj-<sha12>`. Without Node files it keeps the exact old formula
  `sha12(base_image + "\n" + requirements_text)` so old cached project images stay valid.
  With Node files the digest covers the base image (which carries the base Dockerfile hash),
  the validated requirements lines and the raw `package.json` / `package-lock.json` texts.
  Built image IDs are recorded in `tools.json.images` via `_record` as before.
- Build context contains `Dockerfile.proj`, `requirements.txt` when it has lines, and
  `package.json` / `package-lock.json` when Node is enabled.

## 3. Runtime node_modules exposure

- `runner.node_modules_dir(root)`: `$ORDEXA_NODE_MODULES` when it is a directory (the project
  image ENV provides `/app/node_modules`), else `<root>/node_modules` when that is a
  directory; otherwise `None`.
- `runner.link_node_modules(root, target)`: if `<target>/node_modules` does not exist
  (checked with `lexists`, so files, directories and symlinks are all left alone) and the
  dependency directory exists, creates a symlink there. Symlink failure returns `None`
  without raising: the configured command then fails naturally (e.g. executable not found /
  missing module → clear D02), never hiding its own failure.
- `JunitRunner._invoke` calls `link_node_modules(self.root, cwd)` before resolving the
  executable and starting the command. This covers every checkout run (`invoke` /
  `execute_junit`) and the fresh temporary canary directory (`canary`).
- `verifier/job.py` links `node_modules` into the L2 probe root right after extracting the
  commit (when `ORDEXA_NODE_MODULES` is a directory), so command canary and relative
  `./node_modules/.bin/...` commands resolve there too.
- `runner.resolve_executable`: a relative path under `node_modules/` resolves against the
  dependency directory first, then under the root; lexical `..` escapes are refused and a
  symlinked bin (`npm`/`pnpm`) is accepted only when its **real path** stays inside the
  checkout or the real dependency directory. Other relative paths keep the previous
  root-only real-path rule; PATH names still use `shutil.which`.
- Cleanup uses `shutil.rmtree`, which unlinks symlinks inside a directory without following
  them; tests verify the dependency directory and its files survive cleanup.

## 4. Limits

- Only single-root `node_modules` at the checkout root is exposed; monorepo workspaces and
  nested `packages/*/node_modules` need their own setup.
- `pnpm-lock.yaml` and `yarn.lock` are not supported (only `package-lock.json`); projects
  with only `package.json` do not install dependencies.
- `npm ci --ignore-scripts` skips all lifecycle scripts (including native builds).
- Playwright browsers are not downloaded; tests must use `/usr/bin/chromium`
  (`PLAYWRIGHT_CHROMIUM_EXECUTABLE` is set by the base image) with `--no-sandbox` etc. as
  needed. The verifier container remains offline.
- Builder-side L0/L1 runs use the host's installed `node_modules` (or
  `$ORDEXA_NODE_MODULES`); the builder is still responsible for `npm ci` on the host. L2
  uses only the project image built from the committed lock file.
- The project image installs with the base image's Debian Node/npm (trixie versions); no
  version pinning beyond the base Dockerfile hash.

## 5. Tests and budget

- Unit tests (`tests/test_node_runtime.py`, no network/Docker):
  - base Dockerfile has `nodejs npm`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`,
    and a new Dockerfile text gives a different base tag;
  - `proj_dockerfile` Node-only / Python-only / mixed output and DNS mount counts;
  - package JSON validation (invalid JSON, arrays, NaN, UTF-8, 8 MiB cap, lock without
    package, package without lock, oversized requirements unchanged);
  - digest old-formula compatibility, Node changes, package text changes;
  - fake-docker `_project_image` build context and cache record/reuse;
  - symlink creation, env priority, existing-target skip, real-path resolution and
    `rmtree` cleanup safety;
  - `verifier/job.job` host simulation with real `node`, probe and canary symlinks and
    `./node_modules/.bin` executable resolution (skipped if `node` is not in PATH).
- Docker tests (`tests/test_l2_container.py::DockerTests`):
  - `test_base_dockerfile_has_chromium_and_fonts` also checks Node/npm and the Playwright env;
  - `test_node_lock_without_package_is_a_project_image_error` (no Docker needed) checks the
    actionable error statement;
  - `test_node_junit_package_project_NOT_RUN_without_docker` builds the new base image,
    probes `/usr/bin/node`, npm and the Chromium env in the base image, runs a JUnit
    `["node", "tests/node_junit.mjs", "{report}"]` project with `package.json` +
    minimal `package-lock.json` (empty dependency set) under L2, verifies the signed
    statement passes, the node path/version appear in the node ID, and the cached project
    image exists and is recorded in `tools.json`.
- Budget: core code is 15,079 non-blank lines (`python3 tools/check_budgets.py`), +101 over
  14,978 at `aa84861`, below the 16,000 report cap; `tools/build_rules.py --check`,
  `tools/build_omissions.py --check` pass. Help pages at the 1,200-token cap were not edited.
