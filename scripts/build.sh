#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

NODE_VERSION="${NODE_VERSION:-22.21.0}"

ensure_node() {
  if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
    local major
    major="$(node -p 'process.versions.node.split(".")[0]')"
    if [ "$major" -ge 22 ]; then
      return 0
    fi
  fi

  local arch os_name
  case "$(uname -m)" in
    x86_64|amd64) arch="x64" ;;
    aarch64|arm64) arch="arm64" ;;
    *) echo "Unsupported CPU architecture for Node.js: $(uname -m)" >&2; exit 1 ;;
  esac
  os_name="linux"
  local tarball="node-v${NODE_VERSION}-${os_name}-${arch}.tar.xz"
  local base_url="https://nodejs.org/dist/v${NODE_VERSION}"
  local install_dir="${ROOT_DIR}/.local/node-v${NODE_VERSION}"

  if [ ! -x "${install_dir}/bin/node" ]; then
    echo "Installing Node.js v${NODE_VERSION} (${os_name}-${arch}) for frontend build..."
    mkdir -p "${ROOT_DIR}/.local"
    local tmpdir
    tmpdir="$(mktemp -d)"
    trap 'rm -rf "$tmpdir"' RETURN
    curl -fsSL "${base_url}/${tarball}" -o "${tmpdir}/${tarball}"
    curl -fsSL "${base_url}/SHASUMS256.txt" -o "${tmpdir}/SHASUMS256.txt"
    (cd "$tmpdir" && grep " ${tarball}\$" SHASUMS256.txt | sha256sum -c -)
    rm -rf "$install_dir"
    mkdir -p "$install_dir"
    tar -xJf "${tmpdir}/${tarball}" -C "$install_dir" --strip-components=1
  fi
  export PATH="${install_dir}/bin:${PATH}"
}

ensure_node

echo "Building frontend public and operator bundles..."
npm --prefix client ci
npm --prefix client run build

echo "Installing backend dependencies..."
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt

echo "Collecting Django static files..."
python backend/manage.py collectstatic --noinput

echo "Build complete."
