# Test and release

Use an isolated Linux virtual environment on Python 3.14. Install `python -m pip install -r requirements.test.txt`, then run `ruff check .`, `ruff format --check .` and `python -m pytest -q`. The plugin pins Core 2026.10.4. For each newer Core in CI, use a fresh environment with only the specified Home Assistant version installed and run `PYTHONPATH=. python tests/smoke.py`. This loads both platforms and unloads the entry with a temporary config directory and a mocked HTTP response. Use synthetic data only. Before pushing run `gitleaks git --redact` and review staged files for personal paths and identifiers.

Require review and the **gate** check on main. Keep tag protection enabled. Allow repository Actions to create pull requests if using automated version proposals. CI runs the full HACS validator for Marketplace compatibility, including the [MIT license](LICENSE) check. No catalog submission is part of this workflow.

1. Wait for successful **CI Validation** on the latest main push. From **Actions → Release Automation → Run workflow** select main and patch, minor or major. Review the resulting PR. Approve workflow execution if GitHub prompts. Only the manifest version should change. If automated PRs are disabled, run `python .github/scripts/release_version.py --bump patch` on a fresh branch and open the same PR manually.
2. After review, merge the version PR and wait for main push CI. For the first release the already reviewed initial manifest version can be used directly.
3. Run **Release Automation** on main with **draft**. Verify the target SHA, tag, generated notes, bridge prerequisites and upgrade instructions. Marketplace reads the integration folder directly from the tagged repository. No ZIP or PyPI upload is needed.
4. Only a maintainer with release approval should publish the draft. Never reuse a version or move an existing tag. If a release is faulty, prepare a fix and bump again.
