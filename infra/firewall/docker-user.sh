#!/usr/bin/env bash
# Egress firewall rules for StackWatch worker-checks / api containers (SSRF defense in depth).
# Run as root on the Docker host after the compose network is created.
set -euo pipefail

APP_SUBNET="${APP_SUBNET:-172.28.0.0/16}"
POSTGRES_HOST_IP="${POSTGRES_HOST_IP:-}"
REDIS_HOST_IP="${REDIS_HOST_IP:-}"
HOST_PUBLIC_IP="${HOST_PUBLIC_IP:-}"

# Flush existing StackWatch rules if re-applying
iptables -N STACKWATCH_EGRESS 2>/dev/null || iptables -F STACKWATCH_EGRESS

# Allow established and related connections
iptables -A STACKWATCH_EGRESS -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT

# Explicitly allow Postgres and Redis if specified
if [[ -n "$POSTGRES_HOST_IP" ]]; then
  iptables -A STACKWATCH_EGRESS -d "$POSTGRES_HOST_IP" -p tcp --dport 5432 -j ACCEPT
fi
if [[ -n "$REDIS_HOST_IP" ]]; then
  iptables -A STACKWATCH_EGRESS -d "$REDIS_HOST_IP" -p tcp --dport 6379 -j ACCEPT
fi

# Drop traffic to private, loopback, link-local (cloud metadata), CGNAT, and host public IP
for cidr in \
  10.0.0.0/8 \
  172.16.0.0/12 \
  192.168.0.0/16 \
  169.254.0.0/16 \
  100.64.0.0/10 \
  127.0.0.0/8 \
  224.0.0.0/4 \
  240.0.0.0/4; do
  iptables -A STACKWATCH_EGRESS -d "$cidr" -j DROP
done

if [[ -n "$HOST_PUBLIC_IP" ]]; then
  iptables -A STACKWATCH_EGRESS -d "$HOST_PUBLIC_IP" -j DROP
fi

iptables -A STACKWATCH_EGRESS -j RETURN

# Attach to DOCKER-USER if not already attached
if ! iptables -C DOCKER-USER -s "$APP_SUBNET" -j STACKWATCH_EGRESS 2>/dev/null; then
  iptables -I DOCKER-USER 1 -s "$APP_SUBNET" -j STACKWATCH_EGRESS
fi

echo "Applied StackWatch DOCKER-USER egress rules for subnet $APP_SUBNET"
