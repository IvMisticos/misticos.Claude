[ -r "$1/lib/git_identity.sh" ] || return 0
. "$1/lib/git_identity.sh"
PATH=${PATH#"$1":}
mise_shims="${MISE_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/mise}/shims"
case :$PATH: in
  *":$mise_shims:"*) ;;
  *) [ ! -d "$mise_shims" ] || PATH="$mise_shims:$PATH" ;;
esac
if command -v mise >/dev/null; then
  [ -z "${BASH_VERSION-}" ] || eval "$(mise activate bash)"
  [ -z "${ZSH_VERSION-}" ] || eval "$(mise activate zsh)"
fi
export PATH="$1:$PATH"
export HARNESS_PROJECT_DIR="$2"
[ -z "${3-}" ] || export HARNESS_HOOK_PYTHON="$3"
HARNESS_GIT_IDENTITY=$(git_identity_from_environment)
export HARNESS_GIT_IDENTITY
