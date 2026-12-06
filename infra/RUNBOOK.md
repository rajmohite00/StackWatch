# StackWatch Production Operations Runbook

## 1. Deployment Rollout (Production)
1. Confirm CI (`api-lint`, `api-test`, `web-lint`, `web-test`, `security`, `e2e-smoke`) is green for `<sha>`.
2. Trigger `.github/workflows/deploy.yml` with `image_tag=<sha>`.
3. Verify `staging` smoke checks pass, then grant manual reviewer approval for `production`.
4. Post-deploy health verification:
   ```bash
   curl -fsS https://$CADDY_DOMAIN/api/v1/health/ready
   docker compose -f docker-compose.prod.yml ps
   ```

## 2. Host Egress Firewall (SSRF Defense in Depth)
Run as root after Docker networks are created:
```bash
APP_SUBNET=172.28.0.0/16 \
POSTGRES_HOST_IP=<managed-pg-ip> \
REDIS_HOST_IP=<redis-ip> \
HOST_PUBLIC_IP=<vm-public-ip> \
bash infra/firewall/docker-user.sh
```
Verify from `worker-checks` container that requests to `http://169.254.169.254` time out/drop.

## 3. Rollback Procedure
1. Re-run `deploy.yml` with the previous verified `IMAGE_TAG` (do **not** auto-downgrade database migrations unless verified non-destructive).
2. If an emergency schema rollback is strictly necessary, snapshot PostgreSQL first and execute:
   ```bash
   docker compose -f docker-compose.prod.yml run --rm api alembic downgrade <revision>
   ```

## 4. Backup & Quarterly Restore Drill
- **Daily**: Managed PostgreSQL snapshots (14-day retention) + PITR (7 days).
- **Monthly**: Encrypted logical `pg_dump` excluding `check_results`.
- **Quarterly drill**: Restore latest snapshot to an isolated staging DB, verify `alembic current`, row counts on `organizations`/`monitors`/`audit_logs`, and `/api/v1/health/ready` returns `200 OK`.

## 5. Emergency Security Playbooks
- **Fernet Key Rotation**:
  1. Generate a new key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
  2. Prepend it to `ENCRYPTION_KEYS="<new_key>,<old_key>"` and roll out containers.
  3. Run `python -m app.scripts.reencrypt`.
  4. Remove `<old_key>` and redeploy.
- **Session Revocation**:
  ```sql
  UPDATE user_sessions SET revoked_at = now() WHERE revoked_at IS NULL;
  ```
- **External Monitoring**: Point an independent external uptime probe at `https://$CADDY_DOMAIN/api/v1/health/ready`.
