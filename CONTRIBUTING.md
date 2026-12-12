# Contributing

Use Python 3.11 and Node.js 22.14 or a compatible release. From a fresh checkout, create and activate a virtual environment.

```bash
python -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
npm --prefix frontend ci
cd frontend
npx playwright install chromium
cd ..
```

PowerShell activation uses `.\venv\Scripts\Activate.ps1`. Start with [mock mode](README.md#quick-start). Avoid overwriting an existing environment or pointing development tools at shared databases. The [developer guide](docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md) explains the data paths and offline evaluation.

## Before submitting

1. Create a focused branch. Follow [.editorconfig](.editorconfig). Keep generated files, local settings, secrets and runtime databases outside the patch.
2. Add regression coverage and keep existing assertions meaningful. Update the relevant guides for changes to routes, metrics, workflows or deployment.
3. Run the checks below with `ENABLE_MOCK_LLM=true` and `DDGS_ENABLED=false` in your shell. [Pytest setup](tests/conftest.py) redirects application data. The [browser suite](frontend/tests/workspace.test.mjs) uses fixtures and previews the built app.
4. Inspect `git status --short` and `git diff --cached`. Use an imperative commit subject such as `fix(rag): preserve source versions in citations`. Explain behavior changes, test evidence, risks and any migration steps in the pull request. Include offline benchmark conditions for retrieval changes and sanitized screenshots for UI changes.

```bash
python -m compileall -q app.py main.py src tests
python -m pytest -q
cd frontend
npm run lint
npm run build
npm run test:workspace
```

For sensitive issues follow [SECURITY.md](SECURITY.md). Contributions are covered by the [MIT license](LICENSE).
