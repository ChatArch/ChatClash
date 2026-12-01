#!/usr/bin/env bash
# Linux bootstrap. Keep stdin attached to the terminal for clash setup prompts.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install.sh [--dry-run] [--no-start] [-i|-I] [--url-env NAME]
                  [--proxy-auth-env NAME] [--subconverter-url-env NAME]
                  [--home PATH|--home-env NAME] [--daemon|--no-daemon]

Installs uv, managed Python, and chatclash==0.1.11 in a dedicated ChatArch venv,
then runs that venv's clash setup with the supplied options. Linux only.
Download this script, then run it with terminal stdin for interactive secrets.
EOF
}

setup_args=()
dry_run=false
while (($#)); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --dry-run) dry_run=true; shift ;;
    --no-start|--daemon|--no-daemon|-i|-I) setup_args+=("$1"); shift ;;
    --url-env|--proxy-auth-env|--subconverter-url-env|--home|--home-env)
      if (($# < 2)) || [[ "$2" == -* ]]; then
        printf 'missing value for %s\n' "$1" >&2; exit 2
      fi
      setup_args+=("$1" "$2"); shift 2 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; exit 2 ;;
  esac
done

if [[ "$(uname -s)" != Linux ]]; then
  printf 'ChatClash bootstrap supports Linux only; use install.ps1 on Windows.\n' >&2
  exit 1
fi

arch_home="${CHATARCH_HOME:-$HOME/.chatarch}"
if [[ "$arch_home" != /* ]]; then
  printf 'CHATARCH_HOME must be an absolute path.\n' >&2; exit 2
fi
uv_bin="$arch_home/bin/uv"
venv="$arch_home/venvs/chatclash"
cli="$venv/bin/clash"

if [[ "$dry_run" == true ]]; then
  printf 'ChatArch home: %s\n' "$arch_home"
  printf 'Plan: install uv in %s/bin if missing; install managed Python 3.12 in %s/python.\n' "$arch_home" "$arch_home"
  printf 'Plan: create %s if missing; install chatclash==0.1.11; run %s setup.\n' "$venv" "$cli"
  printf 'Setup plan: show effective ChatEnv values; initialize only missing local config; install missing Mihomo; refresh and validate subscription; %s.\n' "$(if [[ " ${setup_args[*]} " == *' --no-start '* ]]; then printf 'leave runtime stopped'; else printf 'start runtime'; fi)"
  printf 'Dry run only: no downloads, writes, or runtime processes.\n'
  exit 0
fi

mkdir -p "$arch_home/bin" "$arch_home/cache" "$arch_home/cache/tmp" "$arch_home/venvs" "$arch_home/python"
export TMPDIR="$arch_home/cache/tmp"
if [[ -e "$uv_bin" && ! -x "$uv_bin" ]]; then
  printf 'Existing uv path is not executable and was not changed: %s\n' "$uv_bin" >&2; exit 1
fi
if [[ ! -x "$uv_bin" ]]; then
  installer="$(mktemp "$arch_home/cache/uv-installer.XXXXXX")"
  trap 'rm -f "$installer"' EXIT
  curl -fsSL https://astral.sh/uv/install.sh -o "$installer"
  UV_UNMANAGED_INSTALL="$arch_home/bin" sh "$installer"
  rm -f "$installer"
  trap - EXIT
fi

UV_PYTHON_INSTALL_DIR="$arch_home/python" UV_CACHE_DIR="$arch_home/cache/uv" "$uv_bin" python install 3.12
if [[ ! -x "$venv/bin/python" ]]; then
  if [[ -e "$venv" ]]; then
    printf 'Existing incomplete venv was not changed: %s\n' "$venv" >&2; exit 1
  fi
  UV_PYTHON_INSTALL_DIR="$arch_home/python" UV_CACHE_DIR="$arch_home/cache/uv" "$uv_bin" venv --python 3.12 "$venv"
fi
UV_PYTHON_INSTALL_DIR="$arch_home/python" UV_CACHE_DIR="$arch_home/cache/uv" "$uv_bin" pip install --python "$venv/bin/python" 'chatclash==0.1.11'
UV_PYTHON_INSTALL_DIR="$arch_home/python" UV_CACHE_DIR="$arch_home/cache/uv" "$uv_bin" pip check --python "$venv/bin/python"
if [[ ! -x "$cli" ]]; then
  printf 'Installed clash launcher is missing: %s\n' "$cli" >&2; exit 1
fi
printf 'Launcher: %s\n' "$cli"
printf 'PATH is unchanged. Run later: %s status -I\n' "$cli"
CHATARCH_HOME="$arch_home" "$cli" setup "${setup_args[@]}"
