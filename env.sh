export DOCKER_CONFIG="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/.docker"
export DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"
