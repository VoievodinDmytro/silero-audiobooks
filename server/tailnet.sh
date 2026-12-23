#!/bin/bash
# Show OpenReader to the owner's own Tailscale devices (not to the internet). Needs root. Undo: tailnet.sh off
if [ "${1:-}" = off ]; then
    tailscale serve --https=3443 off; tailscale serve --https=3444 off
else
    tailscale serve --bg --https=3443 http://127.0.0.1:3003 && tailscale serve --bg --https=3444 http://127.0.0.1:8081
fi
tailscale serve status
