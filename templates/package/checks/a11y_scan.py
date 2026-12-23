#!/usr/bin/env python3
"""Run a native axe-core scan in the package browser and save the full result.

The adapter is deliberately thin: it loads a pinned, integrity-checked engine
file into the real page, runs ``axe.run`` over the requested WCAG tag set after
the page reaches the requested state, and writes the engine's complete result
object. The execution gate reads that object; this script never rewrites the
result into a PASS summary.

Usage (from the package root):
  python3 scripts/a11y_scan.py --out evidence/T01/A-T01-A11Y/axe_report.json \
      --page docs/a11y/page.html --state default \
      --tags wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa --viewport 1024x768
  python3 scripts/a11y_scan.py --out ... --url http://127.0.0.1:4173/checkout \
      --setup-js "document.querySelector('#open').click()" \
      --ready-selector "[role=dialog]" --state dialog-open

Exit codes: 0 scan executed; 2 environment missing; 3 engine integrity error;
4 scan error. Violations are results, not a command failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TAGS = ("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa")
BROWSERS = ("/usr/bin/chromium", "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable", "/usr/bin/chromium-browser")
AXE_TIMEOUT_MS = 120_000


def fail(code: int, kind: str, detail: str) -> int:
    print(json.dumps({"result": kind, "detail": detail}, ensure_ascii=False))
    return code


def engine_lock(engine: Path) -> tuple[bytes, str, str]:
    """Load the engine and prove it against the package's SHA256SUMS."""
    if not engine.is_file():
        raise ValueError(f"engine file missing: {engine}")
    data = engine.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    sums_path = engine.parent / "SHA256SUMS"
    if not sums_path.is_file():
        raise ValueError(f"engine SHA256SUMS missing beside {engine}")
    approved = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            approved[parts[1].strip()] = parts[0].strip().lower()
    if approved.get(engine.name) != digest:
        raise ValueError(
            f"engine integrity mismatch for {engine.name}: {digest} is not in SHA256SUMS")
    version = ""
    version_path = engine.parent / "VERSION"
    if version_path.is_file():
        match = re.search(r"\b(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?)\b",
                          version_path.read_text(encoding="utf-8"))
        version = match.group(1) if match else ""
    return data, digest, version


def parse_viewport(text: str) -> dict:
    match = re.fullmatch(r"\s*(\d{2,5})\s*[xX]\s*(\d{2,5})\s*", str(text or ""))
    if not match:
        raise ValueError(f"viewport must be WIDTHxHEIGHT, got {text!r}")
    return {"width": int(match.group(1)), "height": int(match.group(2))}


def write_result(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def detect_candidate(root: Path) -> str:
    """Bind the report to the active frozen candidate when the host omits it.

    When a current Task exists, only that Task's record may supply the
    candidate. Falling back to another Task's digest would bind the scan to
    evidence it did not run against.
    """
    runs: list[Path] = []
    try:
        state = json.loads((root / "state/STATE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if isinstance(state, dict):
        current = state.get("current") if isinstance(state.get("current"), dict) else {}
        task_id = str(state.get("current_task") or current.get("task_id") or "")
        if task_id:
            runs.append(root / "state/TASK_RUNS" / f"{task_id}.json")
    if not runs:
        runs.extend(sorted((root / "state/TASK_RUNS").glob("*.json"),
                           key=lambda path: path.stat().st_mtime, reverse=True))
    seen: set[str] = set()
    for path in runs:
        if str(path) in seen:
            continue
        seen.add(str(path))
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        digest = str(candidate.get("digest") or doc.get("candidate_digest") or "")
        if digest:
            return digest
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--url")
    source.add_argument("--page", help="local HTML file; navigated as a file:// URL")
    ap.add_argument("--engine", default="vendor/axe-core/axe.min.js")
    ap.add_argument("--browser")
    ap.add_argument("--tags", default=",".join(DEFAULT_TAGS))
    ap.add_argument("--viewport", default="1024x768")
    ap.add_argument("--state", default="default", help="page state label recorded with the result")
    ap.add_argument("--setup-js", default="", help="JS executed after load to reach the state")
    ap.add_argument("--ready-selector", default="", help="wait for this selector to be visible")
    ap.add_argument("--state-probe-js", default="",
                    help="JS expression that must return true when the state is observable")
    ap.add_argument("--ready-timeout", type=int, default=20000,
                    help="milliseconds to wait for --ready-selector (default 20000)")
    ap.add_argument("--page-id", default="")
    ap.add_argument("--actor", default="")
    ap.add_argument("--case-id", default="")
    ap.add_argument("--candidate", default="",
                    help="candidate digest; defaults to the active state/TASK_RUNS record")
    args = ap.parse_args()

    root = Path.cwd()
    candidate = args.candidate.strip() or detect_candidate(root)
    try:
        viewport = parse_viewport(args.viewport)
    except ValueError as exc:
        return fail(4, "SCAN_INPUT_INVALID", str(exc))
    tags = [x.strip() for x in str(args.tags).split(",") if x.strip()]
    if not tags:
        return fail(4, "SCAN_INPUT_INVALID", "no axe tags requested")
    engine_path = (root / args.engine).resolve()
    try:
        engine_path.relative_to(root.resolve())
    except ValueError:
        return fail(3, "ENGINE_INTEGRITY_ERROR",
                    f"engine must live inside the package: {args.engine}")
    try:
        engine_source, engine_sha, engine_version = engine_lock(engine_path)
    except (OSError, ValueError) as exc:
        return fail(3, "ENGINE_INTEGRITY_ERROR", str(exc))
    if args.ready_selector.strip().lower().replace(" ", "") in {
            "body", "html", ":root", "*", "#root", "#app", "main"}:
        return fail(4, "STATE_OBSERVATION_FAILED",
                    f"ready selector {args.ready_selector!r} is always present")
    probe_text = re.sub(r"\s+", "", args.state_probe_js.strip().lower().rstrip(";"))
    if probe_text and (probe_text in {"true", "1", "false", "0", "null",
                                      "document.body", "document.documentelement"}
                       or re.fullmatch(r"[\d+\-*/().]+", probe_text)
                       or re.fullmatch(r"(?:\(\s*\)\s*=>|function\s*\(\s*\)\s*\{?\s*return\s+)"
                                       r"(?:true|1)\s*;?\s*\}?", probe_text)):
        return fail(4, "STATE_OBSERVATION_FAILED",
                    f"state probe {args.state_probe_js!r} is constant")
    if args.page:
        page_path = (root / args.page).resolve()
        try:
            page_path.relative_to(root.resolve())
        except ValueError:
            return fail(4, "SCAN_INPUT_INVALID",
                        f"page must live inside the package: {args.page}")
        if not page_path.is_file():
            return fail(4, "SCAN_INPUT_INVALID", f"page file missing: {args.page}")
        target = page_path.as_uri()
    else:
        target = str(args.url)
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        return fail(2, "ENVIRONMENT_MISSING",
                    f"python playwright is not installed: {type(exc).__name__}")
    executable = args.browser or next((x for x in BROWSERS if Path(x).is_file()), "")
    if not executable or not Path(executable).is_file():
        return fail(2, "ENVIRONMENT_MISSING",
                    "no Chromium executable found; pass --browser or install the engine browser")
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=executable)
            try:
                page = browser.new_page(viewport=viewport)
                page.set_default_timeout(AXE_TIMEOUT_MS)
                if args.page:
                    page.goto(target, wait_until="load")
                else:
                    page.goto(target, wait_until="load")
                if args.setup_js:
                    page.evaluate(args.setup_js)
                state_observed = True
                state_evidence = "page-load"
                if args.ready_selector:
                    page.locator(args.ready_selector).first.wait_for(
                        state="visible", timeout=int(args.ready_timeout))
                    state_evidence = f"selector:{args.ready_selector}"
                elif args.state_probe_js:
                    if not page.evaluate(f"() => Boolean({args.state_probe_js})"):
                        return fail(4, "STATE_OBSERVATION_FAILED",
                                    f"state probe is false: {args.state_probe_js}")
                    state_evidence = f"probe:{args.state_probe_js}"
                elif str(args.state) != "default":
                    return fail(4, "STATE_OBSERVATION_REQUIRED",
                                "a non-default --state needs --ready-selector or "
                                "--state-probe-js so the state is observed, not just labeled")
                page.add_script_tag(content=engine_source.decode("utf-8"))
                axe_version = str(page.evaluate("() => axe.version"))
                result = page.evaluate(
                    "(tags) => axe.run(document, {runOnly: {type: 'tag', values: tags}})",
                    tags)
                actual_url = page.url
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        return fail(4, "SCAN_ERROR", f"{type(exc).__name__}: {exc}")
    if not isinstance(result, dict):
        return fail(4, "SCAN_ERROR", "axe.run did not return an object")
    test_engine = result.get("testEngine") if isinstance(result.get("testEngine"), dict) else {}
    if engine_version and axe_version != engine_version:
        return fail(3, "ENGINE_INTEGRITY_ERROR",
                    f"loaded axe version {axe_version!r} != pinned {engine_version!r}")
    result.update({
        "url": actual_url,
        "viewport": f"{viewport['width']}x{viewport['height']}",
        "browser": Path(executable).name if executable else "",
        "state": args.state,
        "stateObserved": bool(state_observed),
        "stateEvidence": state_evidence,
        "runTags": list(tags),
        "pageId": args.page_id or None,
        "caseId": args.case_id or None,
        "actor": args.actor or None,
        "candidate": candidate or None,
        "engine": {
            "name": str(test_engine.get("name") or "axe-core"),
            "version": axe_version,
            "path": engine_path.relative_to(root).as_posix() if root in engine_path.parents
            else str(engine_path),
            "sha256": "sha256:" + engine_sha,
        },
        "adapter": {
            "path": Path(__file__).resolve().relative_to(root).as_posix()
            if root in Path(__file__).resolve().parents else str(Path(__file__).resolve()),
            "sha256": "sha256:" + hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest(),
        },
        "capturedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
    })
    try:
        write_result(root / args.out, result)
    except OSError as exc:
        return fail(4, "SCAN_OUTPUT_ERROR", str(exc))
    print(json.dumps({
        "result": "SCANNED",
        "out": args.out,
        "engine": result["engine"],
        "url": result["url"],
        "viewport": result["viewport"],
        "state": result["state"],
        "violations": len(result.get("violations") or []),
        "incomplete": len(result.get("incomplete") or []),
        "passes": len(result.get("passes") or []),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
