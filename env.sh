# Sourced by run.sh / update.sh: keeps Python, venv and cache inside this folder.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export UV_PYTHON_INSTALL_DIR="$ROOT/python"
export UV_CACHE_DIR="$ROOT/.uv-cache"
export VIRTUAL_ENV="$ROOT/.venv"
export PATH="$ROOT/bin:$VIRTUAL_ENV/bin:$PATH"
export SUBBER_ROOT="$ROOT"
export PLAYWRIGHT_BROWSERS_PATH="$ROOT/.playwright"
