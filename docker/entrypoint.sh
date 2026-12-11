#!/bin/sh
# Prepare a readable runtime configuration, then run as a non-root user.
#
# With docker-compose the container is started with the host UID/GID so bind
# mounts of data/ and logs/ stay writable by both the CLI and the container.
# When started as root (plain "docker run" with named volumes), copy the config
# and drop to the image's trade user.
set -eu

copy_runtime_config() {
    case "${TRADE_CONFIG:-}" in
        ""|"/app/config/config.toml"|"config/config.toml")
            if [ -f /app/config/config.toml ]; then
                mkdir -p /tmp/trade
                cp /app/config/config.toml /tmp/trade/config.toml
                if [ "$(id -u)" -eq 0 ]; then
                    chown trade:trade /tmp/trade/config.toml
                fi
                chmod 600 /tmp/trade/config.toml
                export TRADE_CONFIG=/tmp/trade/config.toml
            fi
            ;;
    esac
}

copy_runtime_config

# A host shell often exports HTTP(S)_PROXY=127.0.0.1:<port>. Inside a container
# that address is the container itself, so inherited proxy variables make every
# outbound call hang. They are cleared unconditionally; the proxy is configured
# in [okx] proxy in config/config.toml.
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export NO_PROXY="localhost,127.0.0.1"

if [ "$(id -u)" -eq 0 ]; then
    for directory in /app/data /app/logs; do
        mkdir -p "$directory"
        chown trade:trade "$directory" 2>/dev/null || true
    done
    exec setpriv --reuid=trade --regid=trade --init-groups "$@"
fi

# Already unprivileged: bind-mounted directories must be writable by this UID.
for directory in /app/data /app/logs; do
    if [ ! -w "$directory" ]; then
        echo "ERROR: $directory is not writable by uid $(id -u)." >&2
        echo "Create it on the host (mkdir -p data logs), run 'make fix-perms'," >&2
        echo "or match compose.yaml's user: to your uid/gid." >&2
        exit 1
    fi
done

exec "$@"
