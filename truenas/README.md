# AE NetScope TrueNAS App Staging

This directory contains the first TrueNAS Apps packaging draft for AE NetScope.

The official TrueNAS catalog does not read app definitions from this repository. To submit AE NetScope, copy `ix-dev/community/ae-netscope` into a fork of `truenas/apps`, validate it there with the TrueNAS app tooling, and open a pull request against the official catalog.

## Current Target

- AE NetScope image: `ghcr.io/whiteassassins/ae-netscope:v0.3.4-alpha` (pinned by digest in `ix_values.yaml`)
- App version: `0.3.4-alpha`
- TrueNAS apps library: `2.3.22`
- TrueNAS train target: `community`
- Runtime dependencies: PostgreSQL 18 and Valkey 9 (Redis-compatible)
- Default web port: `30080`

## Important Notes

- This package is not ready for upstream submission until it is validated inside a fork of `truenas/apps`.
- Redis is configured as an internal service with password authentication.
- Secrets are exposed as private TrueNAS questions and must not be hardcoded.
- The app uses the published GHCR image, not a local build.
- Every image is pinned by tag and digest, the same way the official catalog does.
- The app runs as the user and group chosen in **User and Group Configuration** (568:568 by default). That user needs write access to the pre-migration backup storage. With a host path, enable **Automatic Permissions** or give the dataset to that user; otherwise the app refuses to run migrations instead of writing backups to temporary storage.
- `npm run release:check` fails when `app_version` or the image tag do not match `VERSION`. When preparing a release, update both, then add the image digest once the release image is published.

## First Setup

Users enter the optional **Initial Setup Token** on the setup screen to create the first administrator. If it is empty, AE NetScope prints a token derived from the **Session Secret** in the app log; the Session Secret itself is not accepted. The optional encryption key questions keep data and backups readable if the Session Secret changes. See the project README section "TrueNAS SCALE First Setup".

## Upstream Checklist

1. Fork `https://github.com/truenas/apps`.
2. Copy `truenas/ix-dev/community/ae-netscope` from this repository into `ix-dev/community/ae-netscope` in the fork.
3. Run the TrueNAS Apps validation workflow/tooling from the fork.
4. Install the app in a TrueNAS test system.
5. Confirm first boot, migrations, health checks, login, restart, upgrade and uninstall.
6. Add screenshots and icon media using the official TrueNAS media process.
7. Open a PR against the official TrueNAS Apps repository.

## Pending Before PR

- Add a real AE NetScope icon URL to `app.yaml` and `item.yaml`.
- Add TrueNAS catalog screenshots.
- Validate the template from inside a fork of `truenas/apps`.
