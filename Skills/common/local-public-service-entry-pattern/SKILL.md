---
name: local-public-service-entry-pattern
description: Check direct LAN connectivity and configure requested local and public web entry points.
metadata:
  version: "0.1.3"
---

# Local/Public Service Entry Pattern

Use this skill when checking private-network service connectivity or exposing a running web service through domain names and HTTPS.

This is the shareable service-exposure pattern. Keep concrete hostnames, IPs, deployment and account policy in the workspace's privately versioned knowledge or local configuration; keep actual keys/tokens/passwords in their existing secret owner, never in a Skill or Git knowledge file. Resolve the current preferred service host and ingress from that private policy before opening a historical catalog. A former catalog location does not select the current application host.

## Direct service-to-service traffic

For a service intended for other machines on a private network, read the workspace deployment policy first. Use the destination's routable internal address and the designated business port. Where that policy calls for unrestricted LAN source addresses, bind the shared listener on all IPv4 interfaces and permit that port without a per-client address list. Preserve application authentication. Do not publish an external route as a side effect of enabling LAN connectivity.

Check application listeners, host firewall, reverse proxy, consumer configuration and startup or shutdown hooks. Health checks and authenticated requests must work across hosts without SSH port forwarding or jump hosts. Check from an actual peer with outbound proxies disabled, verify an authenticated operation, and verify that requests without credentials cannot perform protected operations. Keep backend credentials server-side. Distinguish a managed destination from an address supplied by a web client.

For a direct LAN-only task, stop after validating the internal service. Use the web entry procedure below only for sites meant to have those entries.

## Web entry scope

This skill starts after the application service is running. It covers only the exposure step:

- give the service a local nginx hostname;
- rely on wildcard DNS instead of adding per-service DNS records;
- rely on a shared wildcard certificate instead of creating per-service certificates;
- let the existing public-entry layer map the public hostname back to the local nginx service;
- verify both the local HTTPS route and the public HTTPS route.

It does not cover how to develop, package, supervise, or operate the application itself.

## Architecture Pattern

For a service named `<service>`:

- local nginx host: `<service>.<local-zone>`
- public automatic host: `<service>.<public-zone>`
- local nginx file: `<nginx-sites-dir>/<service>-local.conf`
- shared certificate: `<wildcard-cert-fullchain>` and `<wildcard-cert-privkey>`
- upstream: normally `http://127.0.0.1:<port>` unless the service intentionally listens elsewhere

Only add or update the local nginx service config for normal service onboarding. Do not add per-service DNS records, create per-service certificates, or edit the public tunnel configuration unless the user explicitly asks to change the shared infrastructure.

## Shared Service Identity

Resolve site identity and registration ownership from the current workspace's approved private deployment policy. A catalog may reference that policy, but it is not a credential store and its historical ingress host is not the default application host. If that private policy requires a shared site identity, preserve it through the authorized on-target credential owner; observe any cross-host transfer restriction. Never copy unrelated token stores, account databases or personal profiles. After acceptance, register the entry in the current reviewed catalog or its replacement registry.

## Expected Preconditions

A machine-local copy of this skill should fill in and verify:

- wildcard DNS for the local zone, for example `*.<local-zone> -> <lan-ip>`
- wildcard DNS for the public zone, for example `*.<public-zone> -> <public-entry-ip>`
- a reusable wildcard certificate that covers both zones
- the nginx include convention and service config directory
- the public-entry mechanism, such as FRP, reverse proxy, gateway, or tunnel
- the certificate renewal command and install location

## Add A Service

1. Confirm the service upstream is healthy.

```bash
ss -ltnp | grep '<port>'
curl --noproxy '*' -sS http://127.0.0.1:<port>/<health-or-version>
```

2. Add only the local nginx config.

```nginx
server {
    listen 80;
    server_name <service>.<local-zone>;

    location / {
        proxy_pass http://127.0.0.1:<port>;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_redirect off;
    }
}

server {
    listen 443 ssl;
    server_name <service>.<local-zone>;

    ssl_certificate <wildcard-cert-fullchain>;
    ssl_certificate_key <wildcard-cert-privkey>;

    location / {
        proxy_pass http://127.0.0.1:<port>;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_redirect off;
    }
}
```

3. Test and reload nginx gracefully.

```bash
sudo nginx -t
sudo systemctl reload nginx
systemctl is-active nginx
```

4. Verify the local route with proxy bypass.

```bash
curl --noproxy '*' -sS --resolve <service>.<local-zone>:443:127.0.0.1 \
  https://<service>.<local-zone>/<health-or-version>
```

5. Verify the public automatic route without DNS or tunnel changes.

```bash
curl -sS https://<service>.<public-zone>/<health-or-version>
```

Then open the public URL in a browser when user-facing access matters.

## Final Response

When the service is verified, give the user the final public URL as a bare clickable link, not inside inline code or a fenced code block. This applies to the final user-facing link; commands, paths, and config snippets can still use code formatting.

Example final link:

https://<service>.<public-zone>

## Do Not

- Do not add per-service DNS records when wildcard DNS already covers the host.
- Do not create per-service certificates when a shared wildcard certificate covers the host.
- Do not edit tunnel/public-entry configuration for normal service onboarding.
- Do not print or store certificate private keys, DNS provider tokens, tunnel tokens, API tokens, or passwords in logs or chat.
- Do not leave the common skill with machine-specific paths; put those in the local copy.
