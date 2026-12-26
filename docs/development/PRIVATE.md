# Private phone trial on Windows

The Windows host runs Docker Desktop. The dedicated Tailscale container uses userspace networking and a named identity volume. A second instance of the dashboard shares its network namespace and publishes no host ports. Serve terminates HTTPS on the private node and proxies to Nginx on its own loopback. Local access remains at http://127.0.0.1:5173. Both dashboards use the existing API and database. This trial does not configure public ingress, unattended boot, backups or offline use.

## First start

1. Start the normal stack from the repository root with `docker compose up -d --build --wait`. This creates the trajectory_default network and trajectory-dashboard image.
2. Run `docker compose -f compose.private.yaml up -d tailscale`. If the node needs authorization, follow the device link in `docker compose -f compose.private.yaml logs tailscale`. Keep that link private. Use a personal tailnet and restrict which devices can reach the node on TCP 443 with [access rules](https://tailscale.com/docs/features/access-control/grants). Review existing broad grants as well.
3. Check the device DNS name in the Tailscale admin console. Enable MagicDNS and [HTTPS](https://tailscale.com/docs/how-to/set-up-https-certificates). The certificate name appears in public certificate transparency logs. Choose a non-sensitive machine name. Install Tailscale on your phone and connect to the same tailnet.
4. Create a git-ignored .env.private containing only `PRIVATE_HOST=trajectory.example.ts.net` with the actual lowercase DNS name, without a scheme, port, trailing dot or path. Append `https://trajectory.example.ts.net/api/v1/google/callback` using that name to the existing Google web client's authorized redirect URIs. Keep the local callback too.
5. Run the commands below. The main API reads the optional .env.private on creation. Recreating it clears in-memory sessions. The separate Compose project uses the same file for the gateway name. Only start Serve after confirming that the node belongs to the intended tailnet.

```powershell
docker compose up -d --build --wait
docker compose --env-file .env.private -f compose.private.yaml up -d
docker compose --env-file .env.private -f compose.private.yaml exec -T tailscale tailscale serve --bg http://127.0.0.1:80
docker compose --env-file .env.private -f compose.private.yaml exec -T tailscale tailscale serve status
```

Open the HTTPS URL printed by Serve in the phone browser. Verify Demo, then sign in to Personal with the configured owner. A new Google login invalidates the previous session. Switch off Wi-Fi briefly to verify mobile data access. Keep Docker running and the computer awake. Never enable Funnel for this stack.

## Stop and resume

Stop the private project before taking down the main network. The following leaves both the application data and device identity intact.

```powershell
docker compose --env-file .env.private -f compose.private.yaml stop
```

To resume, start the main project and run the private up and Serve commands above. Recreate the gateway after a dashboard image update. To retire this dedicated node, remove its Serve configuration with `tailscale serve reset` inside that container, remove the node from the admin console, bring down the private Compose project, remove the private callback and PRIVATE_HOST setting, then recreate the main API. Never commit node state or authentication URLs.
