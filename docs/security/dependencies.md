# Python dependencies

`backend/pyproject.toml` states the allowed ranges. The images install from two lock files
that pin every package, including indirect ones, to an exact version **and hash**:

| File | Used by |
|---|---|
| `backend/requirements.lock` | Production image (`docker build ./backend`): runtime packages only |
| `backend/requirements-dev.lock` | `docker compose` and CI: also tests, linters and type checks |

`pip install --require-hashes --no-deps` refuses any package whose hash differs, so a
replaced or tampered upload fails the build instead of being installed.

## Updating

After changing dependencies in `pyproject.toml`, or to pick up new releases, regenerate
both files with Python 3.12 on Linux (the image's platform):

```bash
docker run --rm -v "$PWD/backend:/b" -w /b python:3.12-slim sh -c '
  pip install -q pip-tools &&
  pip-compile -q --generate-hashes --strip-extras --allow-unsafe --no-emit-index-url \
    -o requirements.lock pyproject.toml &&
  pip-compile -q --generate-hashes --strip-extras --allow-unsafe --no-emit-index-url \
    --extra dev -o requirements-dev.lock pyproject.toml'
```

Add `--upgrade` (or `--upgrade-package NAME`) to move to newer versions. Then rebuild the
images (`docker compose build api migrate worker beat`), run the checks, and commit
`pyproject.toml` and both locks together. CI's pip-audit runs on the dev lock.

JavaScript dependencies are pinned by `frontend/package-lock.json` (`npm ci`).
