# Changelog

All notable changes to AE NetScope will be documented in this file.

## Unreleased

### Security

- Stopped accepting `SESSION_SECRET` as the initial setup token. Without `INITIAL_SETUP_TOKEN`, AE NetScope now derives a one-time token from the session secret and prints it in the application log at startup while no administrator exists, or with `python -m app.setup_token_cli`. The session secret, which also signs sessions and backs the encryption keys, is no longer typed into a browser.
- Added optional TrueNAS questions for the initial setup token and for dedicated data, MFA and backup encryption keys with their fallback keys, so changing the Session Secret no longer has to make encrypted data and backups unreadable.
- Warned at startup, outside local development, when encryption keys still fall back to `SESSION_SECRET`.
- Kept the keys that data and backups used to fall back to (`MFA_ENCRYPTION_KEY`, `SESSION_SECRET`) as decryption candidates, so setting a dedicated key, or only the MFA key, no longer makes existing encrypted fields or older backups unreadable.
- Counted failed sign-ins per account and source address, so someone entering wrong passwords no longer locks the account owner out. Unknown emails are counted the same way, so a lockout no longer reveals that an account exists. A higher account-wide limit, `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` (100 by default), still locks the account against guessing from many addresses.
- Counted concurrent failed sign-ins atomically, so parallel attempts can no longer slip past the lockout.
- Revoked integration tokens when an administrator deactivates an account from the edit form, as deleting it already did. Reactivating the account no longer brings old tokens back.
- Removed passkeys when a user changes their password or an administrator resets it, so a passkey added by someone who knew the old password stops working.

### Added

- `python -m app.account_recovery_cli --email <email>` recovers an account from the server when no administrator can sign in, for example after losing the only administrator's authenticator. It asks for the new password instead of printing one.

### Fixed

- Rejected IPv6 addresses and networks with a zone, such as `fe80::1%eth0`, and IPv4-mapped IPv6 addresses such as `::ffff:192.168.1.10`. They were stored as different records from the same address, so the duplicate check let them through, and a long zone made PostgreSQL answer with a server error.
- Trimmed spaces around IP addresses, network CIDRs and gateways, as names already were, and treated a blank gateway as none.
- Refused to change a network's CIDR when an assigned IP would become its network or broadcast address, and rejected backups with such IPs or gateways on import.
- Added the **User and Group Configuration** question to the TrueNAS app. The template already used it, so installing from the TrueNAS interface failed.
- Moved the TrueNAS app to apps library `2.3.22`, the AE NetScope `v0.3.4-alpha` image, PostgreSQL `18.7`, Valkey `9.2.1` and the current TrueNAS helper images, all pinned by digest. It still installed `v0.1.9-alpha`.
- Limited the TrueNAS **Session TTL** question to 7 days and **Max Import JSON Size** to at least 1024 bytes, the backend's limits. Larger or smaller values stopped the app from starting.
- Removed the TrueNAS option to allow requests when Redis rate limiting fails, which always stopped the app from starting, and the **Additional Storage** question, which the template never mounted.
- Refused to run migrations on TrueNAS when the pre-migration backup storage is not writable, instead of writing the backup to temporary container storage that is lost on restart.
- Pointed inventory backups on TrueNAS at the persistent backup storage, and turned automatic updates off with the variable the backend actually reads.
- Made `npm run release:check` fail when the TrueNAS `app_version`, image tag or READMEs do not match `VERSION`.

## v0.3.4-alpha - 2026-11-18

### Fixed

- Consumed the authenticator code used to confirm or disable TOTP, so it cannot be replayed to sign in or to turn TOTP off within the same time window.
- Rejected a reference ID of `0` for subnets, VLANs, interfaces and devices with `404`, instead of storing a reference to a record that does not exist.
- Summarized subnet capacity and average usage from IPv4 subnets, and wrote the capacity of IPv6 subnets as a power of two, such as `2^80`, instead of an imprecise exponent. VLAN capacity and usage follow the same rule.
- Reported sessions that ended through inactivity as inactive in user management, and stopped counting them as revoked.
- Applied the session, audit and passkey retention settings every six hours while the application runs, not only at startup.
- Refused to start an automatic update while another one started in the last 30 minutes is still running, and refused to run a templated update command without a release tag.
- Marked expired integration tokens as expired instead of showing them as active.
- Kept an enabled built-in MCP server switchable off from the MCP page when the MCP SDK is not available, and hid its endpoint while unavailable.
- Rejected a blank maintenance message, and account languages that the interface does not include. Regional variants such as `es-mx` are still accepted.
- Kept the first revocation time and a single audit event when an integration token or a user session is revoked again.
- Stopped reporting a missing gateway for point-to-point and single-host subnets (`/31`, `/32`, `/127`, `/128`).
- Answered a malformed passkey credential with `400` or `401` instead of a server error.
- Counted each device once per service name on the dashboard.
- Audited automatic updates started from the web interface and initial setup attempts with an invalid setup token.
- Removed the pre-restore backup after a failed restore, and applied backup retention only after a successful one, so failed attempts no longer push older backups out.
- Used `DATABASE_URL`, when set, for the PostgreSQL backup taken by the container entrypoint before migrations.
- Showed updates as unavailable when GitHub releases cannot be checked, instead of reporting the installation as up to date.
- Listed the inventory export permission on the roles page, and disabled the export buttons for roles without it.
- Matched the translated role name in the user search, and labelled revoked sessions as revoked instead of expired.
- Showed a message when the update history cannot be loaded, instead of loading indefinitely.
- Reported a failure when other sessions cannot be closed, and cleared earlier errors when confirming or disabling TOTP.
- Returned the interface to the saved language when leaving the settings page without saving a language change.
- Allowed turning maintenance mode off without a message, keeping the stored message for the next activation, and asked for a message in the interface before enabling it.
- Refused to disable TOTP when it was never enabled, and to confirm it again when it is already enabled.
- Audited failed password checks when creating an integration token.
- Kept a single audit event when an already inactive user or device is deactivated again, and skipped auditing user updates that change nothing.
- Refused to reset multi-factor authentication for an account that has none, instead of revoking its sessions.
- Upgraded outdated password hashes from every password prompt, not only at sign-in.
- Recorded the starting version of untagged automatic updates, so a restart on a new version is reported as succeeded instead of unknown, and named them in the update history.
- Stopped the audit log from loading indefinitely when it cannot be read, explained a failed refresh, and added settings and integration filters.
- Asked for confirmation before starting an automatic update, kept the button disabled once it has started, and explained when another update is already running.
- Cleared earlier errors and messages in the security settings, and translated unknown browsers and systems in the session list.
- Disabled closing other sessions for your own account when only the current session is active, and cleared earlier success messages in user management when a later action fails.
- Started each new integration token as read-only with the default expiry, instead of reusing the previous token's access.
- Trimmed inventory names and rejected blank ones, so padded names no longer create duplicates.
- Limited device, subnet and service statuses to the values the interface offers, accepting common Spanish names and any letter case.
- Required warranty expiry dates in `YYYY-MM-DD` format, stored a blank value as empty, and required a service protocol, stored in lowercase.
- Accepted MAC addresses written with hyphens, Cisco dotted groups or no separators, stored as lowercase colon pairs.
- Restored backups from earlier versions that contain values the stricter rules reject: unrecognized statuses become `unknown`, a blank protocol becomes `other`, and a warranty that is not a date moves into the device notes.
- Reported IP addresses of deactivated devices as inactive, with a matching filter.
- Recorded the client address in every audit event, including inventory changes.
- Explained validation and conflict errors through the MCP server, instead of a generic message.
- Set short Redis connection timeouts, so an unreachable Redis no longer holds sign-in and health checks.
- Kept the last loaded inventory and showed a warning when part of it cannot be loaded, instead of showing empty lists.
- Reported network failures in device details, prevented repeated actions while one is running, and kept the panel on the device opened last.
- Explained inventory save errors, such as an IP outside the subnet or IPs a CIDR change would leave out, and limited form fields to the lengths the API accepts.
- Colored device status dots by status, and showed expired warranties apart from those expiring soon.
- Asked before discarding unsaved notes and before deactivating a device, and hid deactivation for inactive devices.
- Opened the first subnets in the topology when the inventory loads after the view.
- Kept the confirmation visible after deleting a subnet, IP address, service or VLAN.
- Answered unknown API paths with `404` instead of the web page when the interface is served by the application.
- Listed five recent devices on the dashboard when devices have several addresses, chose the busiest subnet from every subnet, and summarized service status by relevance instead of alphabetical order.
- Loaded subnet and VLAN address counts with grouped queries instead of one query per subnet.
- Trimmed optional inventory details and stored blank ones as empty, so they no longer count as documented.
- Gave every tab of a session the same CSRF token, so opening a new tab no longer breaks saves in the others.
- Accepted authenticator codes written with a space or hyphen, as authenticator apps display them.
- Kept the session readable during maintenance, showed the maintenance notice on the sign-in screen, and returned to sign-in with an explanation when the session ends while the app is open.
- Reported whether a backup of the current inventory fits the restore limit, and explained backups that are too large to restore.
- Cleared failed password attempts after a passkey sign-in.
- Explained rate limits, outages and unsupported passkeys on the sign-in screen instead of reporting invalid credentials.
- Sent a browser to sign-in when another one completed the initial setup.
- Kept unlisted service protocols in the edit form and added an unknown status filter for services.
- Stopped reporting an unchanged account email as changed, and cleared a rejected password from the email form.
- Left protected values that no configured key can decrypt untouched at startup, instead of re-encrypting the ciphertext and making it unrecoverable after a key rotation without its fallback key, and skipped the full scan when no rotation is configured.
- Revoked integration tokens when a password is changed or reset, multi-factor authentication is reset, or the account is deactivated.
- Rejected time zones that browsers cannot use, passwords made only of spaces, and blank integration token and passkey names.
- Downloaded the JSON backup as a file, and put identifying columns first in CSV exports.
- Read a full page of GitHub releases, so an older stable release stays visible behind many prereleases.
- Removed revoked and expired integration tokens after the session record retention period.
- Kept every page working with an unsupported time zone or a value that is not a date, and kept a saved time zone that the browser lists under another name.
- Opened the preferred initial view after signing in.
- Listed printers, phones, sensors, IoT and access-control devices as physical hardware.
- Requested release history by channel, and offered release screenshots as links.
- Searched and grouped older audit events through the API.
- Stopped counting your own actions as unread notifications.
- Explained why a restore was rejected and that the inventory was not changed.
- Rejected a pasted setup token with accented or other non-ASCII characters with `403` instead of a server error.
- Answered requests that need protected data no configured key can decrypt with `503` and the missing key setting, instead of a server error.
- Started automatic updates only for published releases newer than the installed version, since migrations cannot be undone.
- Added indexes on the subnet, interface, device, VLAN and actor columns used by inventory and audit queries (migration `0016_foreign_key_indexes`).
- Recorded interface, address and service changes as the device's last change.
- Kept the language and time zone of the setup screen for the first administrator.
- Rejected a subnet for an interface without an IP address, instead of ignoring it.
- Searched audit event types and actors across the whole history, not only the latest 2,000 events.
- Ended the session on sign-out without requiring a CSRF token, and reported the remaining time of a rate limit window in `Retry-After`.
- Opened the same record again from search and notifications, and stopped reselecting a record reached through navigation after saving another one.
- Used the bundled language for regional variants such as `es-MX`, and the browser language on a first visit.
- Kept the unknown status of subnets and services in their edit forms.
- Told users when signing out could not reach the server, and offered signing out from the mandatory password change.
- Explained whether the current or the new password was rejected.
- Asked for an IP address when a subnet is chosen for a new interface.
- Copied temporary passwords on installations reached over plain HTTP.

### Documentation

- Documented `FORWARDED_ALLOW_IPS` for installations behind a reverse proxy, and passed it through `compose.yaml` and `.env.example` with the existing default of `127.0.0.1`. Without it, every request behind a proxy shares the proxy's address for rate limits, sessions and audit records.

### Dependencies

- Updated the web dependencies to their latest compatible releases, including i18next, react-i18next, Recharts, Lucide, ESLint, typescript-eslint and Testing Library.
- Raised the minimum versions of FastAPI, SQLAlchemy, email-validator and pwdlib to their current releases.

## v0.3.3-alpha - 2026-11-13

### Fixed

- Validated the subnet of an IP address given when creating a device or adding an interface. A subnet that does not exist now returns 404 and an IP outside the selected subnet returns 422, matching the IP address endpoints.
- Rejected `null` for required fields in partial updates of devices, subnets, VLANs, IP addresses and services with a 422 response, instead of a misleading "already exists" conflict or, for services, a server error.
- Normalized interface MAC addresses and names when restoring a JSON backup, matching the API.
- Reset the failed sign-in counter when an account lockout expires, so a single mistyped password after the lockout no longer locks the account again.
- Reported the same primary IP address for a service as for its device when the device has several addresses.
- Stopped showing "Your session expired" to visitors who had never signed in on that browser.
- Kept a hardware warranty valid through the whole local day of its expiry date instead of expiring it at UTC midnight.
- Linked the technical notes card on the dashboard to the notes page, and stopped counting notes that contain only whitespace.
- Allowed an explicit `null` to detach an IP address from its subnet or clear a subnet gateway in the same request that changes the address or CIDR, instead of validating against the previous value.
- Listed IP addresses and subnets in numeric order, so `10.0.0.2` comes before `10.0.0.11`, including the subnets shown on the dashboard.
- Rejected reusing the current password when changing it, so a temporary password issued by an administrator cannot stay in use after the mandatory change.
- Rejected the network and broadcast addresses of IPv4 subnets as host IP addresses and gateways. `/31` and `/32` subnets are not affected, and existing records are not changed.
- Expanded nested values in CSV exports into separate columns, such as `vlan.vlan_id` for subnets, instead of writing raw objects.
- Accepted backups exported from any valid inventory: device names that differ only in case and repeated services on a device no longer block a restore.
- Offered a newer stable release to prerelease installations, such as 0.4.0 to a 0.3.2-alpha installation.
- Required a username with at least two non-whitespace characters during initial setup, matching other accounts.
- Limited IP assignment types to `static`, `dhcp` and `reserved`, accepting any letter case. Migration `0015_assignment_type_values` normalizes existing values; unsupported values become `static`.
- Translated the audit events for created and revoked integration tokens.
- Kept notifications working when browser storage is unavailable.
- Showed the last change of recent devices in the user's time zone and date format.
- Attached the backup download link to the page before starting the download, so browsers that ignore detached links still save the pre-restore backup.
- Stopped the container publishing workflow when the release tag does not match `VERSION` or the release channel.
- Explained why initial setup failed instead of always showing "Initial setup could not be completed": an invalid token, invalid email, username or password, too many attempts, or an unavailable service now each have their own message.
- Ignored surrounding spaces in a pasted initial setup token.
- Accepted account emails on local network domains such as `admin@truenas.local` and `admin@nas.home.arpa` for setup, sign-in and user management.

### Documentation

- Documented that TrueNAS SCALE installations use the app's Session Secret as the initial setup token, and added a first-setup troubleshooting table to the README.

### Verified

- Added regression tests confirming the MCP HTTP transport rejects revoked, expired and deactivated-account integration tokens, contributed by ViviBeri in #25.

### Dependencies

- Updated jsdom to 31 and refreshed the web lockfile to the latest compatible releases.
- Raised the minimum versions of FastAPI, pydantic-settings, pytest-asyncio and Ruff to their current releases.
- Documented Node.js 24.15 as the minimum version for the web toolchain and declared the supported range `^24.15.0 || >=26.0.0` in `web/package.json`, matching the engine requirement of jsdom.

## v0.3.2-alpha - 2026-11-12

### Added

- Added a dedicated MCP page for managing integration tokens and finding client setup guidance, with navigation limited to accounts that can read inventory.
- Added a built-in MCP server that administrators can enable or disable from the MCP page. It serves the inventory tools at `/mcp` on the application's existing address and port, authenticates every request with an integration token, records changes in the audit history and stays disabled by default. Migration `0014_embedded_mcp_server` stores the setting, and the container image now includes the MCP SDK.

### Changed

- Stored device types as language-neutral keys such as `server`, `workstation` and `access_point`. The API, imports, backups and MCP tools accept the previous Spanish labels and common English names and normalize them, and reject unknown types with the list of accepted values. Migration `0013_device_type_keys` converts existing devices; unrecognized custom types become `other`.

### Fixed

- Fixed devices created through the API or MCP tools with English type names showing an untranslated badge and the wrong type in the edit form.
- Fixed searches in the device, hardware, note and service lists so they also match the displayed device type label, such as "Access Point" or "Servidor", not only the stored key.
- Fixed the inventory API search and the MCP `search_inventory` tool so device and service searches also match device type labels and legacy names, such as "Access Point" or "Servidor".

### Security

- Updated the transitive development dependency `source-map-js` to a patched release.
- Pinned the transitive development dependency `minimatch` to a patched release that fixes a denial of service through glob pattern amplification.

### Dependencies

- Updated the web runtime and tooling dependencies, including React, i18next 27, react-i18next 18, Lucide, Vite, Vitest 5, ESLint, typescript-eslint, jsdom, Testing Library and the Node and React type definitions. TypeScript stays on 6.0 until typescript-eslint supports TypeScript 7.
- Raised the minimum versions of the API dependencies to their current releases, including FastAPI, Starlette, SQLAlchemy, Alembic, Uvicorn, asyncpg, psycopg, cryptography, pydantic-settings and webauthn.
- Updated the GitHub Actions used in CI and container publishing to their current major versions.

## v0.3.1-alpha - 2026-10-01

### Security

- Created decrypted backup output and temporary plaintext files with owner-only permissions from the moment they are opened, including when the process umask permits access to other local users.
- Created the initial administrator password file with owner-only permissions before committing the account, rejected existing files or symlinks, and removed a newly created credential file if setup fails.
- Cleared user-management and audit caches when the signed-in account or its permissions change, and ignored late responses from the previous session to prevent cross-account data from appearing in the browser.
- Updated the transitive development dependency `brace-expansion` to a patched release.

### Changed

- Advanced the development version to the 0.3.1 prerelease channel. Version 0.3.0 remains the latest stable release.

### Verified

- Added regression tests for private backup and bootstrap files, account switching, late responses, and permission changes.
- Confirmed the fixes against the existing container runtime contract used by the official TrueNAS SCALE catalog; no catalog definition or database migration changed.

## v0.3.0 - 2026-09-29

### Added

- Added an optional MCP gateway with 15 inventory tools over stdio and Streamable HTTP for search, device details, dashboard totals, passive quality checks, and inventory creation or editing.
- Added named, expiring and revocable read-only or read/write integration tokens in Settings, with password verification, hash-only storage, and enforcement of the owner's current permissions.
- Added SQL-filtered, paginated inventory search and migration `0012_integration_tokens` for token storage.
- Added English and Spanish integration settings and gateway setup documentation.

### Fixed

- Preserved browser cookie authentication and CSRF protection when proxies forward Basic, Digest or unrelated Bearer credentials; recognized integration tokens retain their scope and cannot fall back to browser cookies.
- Fixed audit log search returning no results when matching text inside audit messages, which are stored encrypted and cannot be matched by a database `LIKE`.
- Fixed the device list and device responses reporting an arbitrary interface address when a device has more than one interface.
- Fixed a network CIDR change silently leaving assigned IP addresses outside the new range; the change is now rejected while those addresses remain assigned.
- Fixed the maintenance-mode middleware wrapping the downstream request in its own error handler, so application errors no longer re-enter its fallback path.
- Fixed the automatic update route substituting the untrimmed release tag into the configured command after validating the trimmed value, and rejecting a supplied blank tag instead of launching the command with an unsubstituted placeholder.

### Security

- Restricted integration tokens to inventory reads and permitted writes, excluding deletion, exports, restores, administration and token management.
- Updated the transitive development dependency `undici` to a patched release.
- Updated the transitive `browserslist` dependency to a patched release that fixes unbounded cache growth and an untrusted custom-stats prototype write.

### Changed

- Moved version 0.3.0 to the stable release channel while retaining the project's early-preview deployment guidance.
- Updated the web runtime and tooling dependencies, including React, i18next, react-i18next, Lucide, Recharts, Vite, Vitest, ESLint, typescript-eslint, Testing Library, jsdom, and the Node type definitions.
- Raised the API dependency floors for FastAPI, Starlette, SQLAlchemy, Alembic, Uvicorn, Redis, psycopg, cryptography, pydantic-settings, pwdlib, aiosqlite, setuptools, Dramatiq, and the development toolchain.
- Held TypeScript on the 6.x line because typescript-eslint does not yet support TypeScript 7.
- Removed the unused browser-side GitHub releases request, which the API content security policy blocks through `connect-src 'self'`.
- Cached the derived field-encryption key so reading a list of records no longer runs one key derivation per encrypted value.

### Verified

- Added MCP protocol, token authorization and proxy-session regression coverage.
- Validated the official TrueNAS catalog runtime contract in isolated containers, including migration from schema 0011, encrypted inventory preservation, browser and token access, restart persistence and custom runtime IDs; validation on a physical TrueNAS appliance remains outstanding.
- Verified the complete API and web test suites, lint checks, frontend production build, SQLite migration upgrade and check, dependency audits, secret scan, tracked-artifact check, and release metadata alignment.
- Added regression coverage for encrypted audit search, stable device primary addressing, network CIDR changes that would strand IP addresses, and maintenance-mode error handling.

## v0.2.0-alpha.1 - 2026-08-21

### Fixed

- Fixed the Hardware view silently hiding physical assets whose imported or API-created device types use English, mixed case, aliases, or custom labels.
- Fixed browser password managers treating the global navigation search as a credential username field when opening Settings.

### Changed

- Classified hardware through normalized physical-device aliases and populated asset metadata while continuing to exclude virtual machines and containers.
- Added explicit search, password, passkey-name, and one-time-code autocomplete semantics to account security controls.

### Verified

- Added regression coverage for localized, aliased, mixed-case, custom, and virtual device classifications.
- Verified the complete API and web test suites, lint checks, frontend production build, dependency audits, secret scan, tracked-artifact check, coverage thresholds, and release metadata alignment.

## v0.2.0-alpha - 2026-08-12

### Security

- Added authenticated application-level encryption for sensitive inventory details, session metadata, audit messages, audit IP addresses, persisted restore backups, and PostgreSQL pre-migration dumps.
- Added independent data and backup encryption keys with controlled fallback-key rotation and a recovery CLI for encrypted backups.
- Added absolute and idle session expiration, bounded activity updates, and broader session revocation after identity, password, MFA, role, lock, and account-status changes.
- Added constant-cost password verification for unknown, inactive, and locked accounts and HMAC-protected Redis rate-limit identifiers.
- Added startup rejection for placeholder managed-deployment secrets, unauthenticated Redis, and fail-open rate limiting, plus an explicit warning for HTTP-only managed deployments without secure cookies.
- Added cross-site mutation rejection, stricter CORS and browser security headers, non-cacheable API responses, hidden managed-deployment OpenAPI schemas, minimal public liveness output, and hidden SQL query parameters.
- Hardened the Compose stack with a read-only application filesystem, temporary writable memory, dropped capabilities, process limits, no-new-privileges, Redis protected mode, and PostgreSQL SCRAM initialization.
- Removed unnecessary build utilities from the runtime container and suppressed the Uvicorn server header.
- Prevented plaintext values beginning with the encrypted-value marker from bypassing field encryption or blocking key migration.
- Added bounded, coalesced, negatively cached, and rate-limited GitHub metadata requests to prevent unauthenticated request amplification.
- Applied request-body limits to JSON-bearing `DELETE` endpoints, including TOTP removal.
- Separated administrator self-service recovery from user management and required current-password verification before passkey deletion.
- Added account lockout accounting for invalid TOTP attempts, atomic TOTP replay prevention, and atomic single-use WebAuthn challenges.
- Added audit events for initial setup, logout, and failed passkey authentication without recording submitted credentials.
- Updated the transitive `nanoid` dependency to a patched release.

### Changed

- Added reversible Alembic migrations for session activity tracking and encrypted-field storage, including safe decryption before schema downgrade.
- Preserved TrueNAS HTTP compatibility while making Redis rate limiting fail closed by default in managed deployments.
- Preserved upgrades for existing TrueNAS installations with non-placeholder internal passwords of any historical length and custom runtime UIDs that cannot write to `/app/backups`.
- Updated deployment, key-rotation, backup-recovery, and host-encryption guidance.
- Replaced CSP-incompatible dynamic progress styles with native progress elements.

### Verified

- Added regression tests for key rotation, tamper detection, encrypted database storage, encrypted backup recovery, session idling, runtime configuration, cross-site requests, migration upgrades, and encrypted downgrades.
- Added regression tests for ciphertext-prefix handling, bounded `DELETE` bodies, GitHub request coalescing, administrator self-recovery boundaries, TOTP lockout and replay, passkey verification, single-use WebAuthn challenges, and authentication audit events.
- Validated a production image against isolated PostgreSQL 18 and Redis 8 containers, including real migrations, encrypted values at rest, backup decryption, hidden OpenAPI, and minimal health output.
- Validated the TrueNAS runtime contract with UID/GID 568, PostgreSQL 18.4, Valkey 9.1.1, HTTP cookies, omitted dedicated encryption keys, and migration to the current schema head.

## v0.1.9-alpha - 2026-08-05

### Changed

- Improved user administration so rapid user switching cannot display stale session data and edits to the signed-in account update the application header immediately.
- Improved Health, administrative settings, and Updates so failed or overlapping requests cannot leave stale success states or overwrite newer results.
- Improved release selection to use semantic version ordering instead of relying on the order returned by GitHub.
- Hardened language, regional-preference, and interface-setting persistence when browser storage is unavailable or blocked.
- Added consistent visible keyboard focus styles across search, select, form, and action controls.
- Raised automated API and frontend coverage requirements and expanded regression coverage for API clients, bootstrap behavior, users, settings, updates, date/time handling, and WebAuthn helpers.
- Updated release and TrueNAS submission checklists to reflect the MIT license and the English-first localization model.

### Security

- Updated `cryptography`, `undici`, and `brace-expansion` to patched compatible releases.
- Added dependency-audit verification after the security updates.

### Fixed

- Fixed stale sessions appearing after switching quickly between users.
- Fixed stale signed-in identity after an administrator edits their own account.
- Fixed Health displaying a previous Ready state after a refresh failure.
- Fixed Settings failures and stuck saving states when `localStorage` is blocked.
- Fixed one failed administrative endpoint discarding valid results from the other settings endpoints.
- Fixed competing update and release-history requests overwriting newer responses.

### Verified

- API suite passes with `99` tests and at least `85%` coverage.
- Web suite passes with `121` tests and at least `85%` statements, functions, and lines coverage.
- API and web lint, frontend build, dependency audits, release metadata validation, and repository hygiene checks pass.

## v0.1.8-alpha - 2026-07-20

### Added

- Added passive inventory-quality checks with documentation scoring, categorized findings, relationship summaries, and navigation to affected records.
- Added an About page with project, creator, company, license, repository, support, and installed-version information.
- Added repository statistics, system health, installed-version visibility, update state, and improved notifications to the top bar.
- Added regional preferences for time zone, date format, and 12/24-hour display.
- Added account-session management, TOTP authentication, WebAuthn/passkey support, maintenance mode, and update-attempt history.
- Added richer user-management details, editable account identity and roles, activation controls, MFA/passkey visibility, session counts, and individual session revocation.
- Added release-history and changelog browsing to the Updates view.
- Added an administrative search-engine visibility policy backed by dynamic `robots.txt`, `X-Robots-Tag`, and HTML robots metadata.
- Added Alembic migrations `0006` through `0008` for regional/security settings, language capacity alignment, and the search-indexing policy.
- Added regression tests for account security, maintenance behavior, user administration, updates, repository information, About, quality checks, notifications, and crawler policy behavior.

### Changed

- Expanded English and Spanish translation coverage across inventory, administration, support, quality, updates, and account workflows.
- Improved Settings organization with browser-local interface preferences and permission-gated administrative controls.
- Improved the Users view for repeated administrative work and clearer high-risk account actions.
- Improved the Updates view with cached GitHub release data and graceful behavior when GitHub is temporarily unavailable.
- Improved footer and top-bar navigation while keeping version and project information visible without obstructing the workspace.
- Updated all project, API, web, Docker, Compose, release, and staged TrueNAS image markers to `0.1.8-alpha`.

### Security

- Kept search-engine indexing blocked by default and fail-closed if the policy cannot be loaded.
- Added encrypted TOTP secret storage and CSRF-protected account-security operations.
- Added cache controls and permission checks around administrative, session, and user-management responses.
- Kept TrueNAS-managed installations on their platform update path and limited in-app automatic updates to explicitly configured Docker deployments.
- Updated `brace-expansion`, `postcss`, and `nanoid` to patched releases after dependency security advisories.

### Fixed

- Fixed long activity text and management controls that could overlap or lose clarity at narrower widths.
- Fixed stale installed-version references across runtime metadata, tests, container tags, documentation, and staged TrueNAS metadata.
- Fixed the active document robots directive so it changes immediately after an administrator updates the crawler policy.

### Verified

- API suite passes with `96` tests.
- Web suite passes with `102` tests.
- Ruff, ESLint, the production web build, Alembic upgrade/check, release metadata validation, and local crawler-policy checks pass.
- npm and Python dependency audits report no known vulnerabilities.

## v0.1.7-alpha - 2026-07-12

### Added

- Added atomic initial-setup ownership state and an installation-token requirement for fresh non-local deployments.
- Added HMAC-SHA256 protection for persisted session and CSRF token hashes with transparent migration of legacy hashes.
- Added bounded retention for expired sessions, revoked sessions, audit history, and pre-migration PostgreSQL backups.
- Added request-body enforcement that counts streamed bytes even when `Content-Length` is absent.
- Added PostgreSQL migration validation to CI in addition to SQLite migration tests.
- Added security regression coverage for setup protection, export authorization, cache controls, legacy sessions, retention, request limits, SQLite foreign keys, and migration state.
- Added the first internationalization milestone using `i18next` and `react-i18next`.
- Added canonical English and Spanish locale files with automatic locale discovery.
- Added manual language selection in Settings with immediate preview and account persistence.
- Added `preferred_language` to user accounts through a non-destructive Alembic migration and a CSRF-protected preference endpoint.
- Added translation validation for key parity, empty values, interpolation variables, English fallback, UTF-8 integrity, mojibake, control characters, and suspicious invisible characters.
- Added an upgrade test proving that the language migration preserves existing users and assigns English as their initial preference.
- Added per-dependency latency, total diagnostic duration, and stable translatable message codes to the detailed health endpoint.
- Added a more useful System status view with healthy-check counts, degraded dependency emphasis, runtime endpoints, retry handling, and optional 30-second auto-refresh.

### Changed

- Added a dedicated `inventory:export` permission for admins and operators; viewers remain read-only without bulk export access.
- Built PostgreSQL URLs from structured connection components so reserved characters in passwords remain valid.
- Enabled SQLite foreign-key enforcement to match production referential-integrity behavior.
- Restricted detailed database and Redis health diagnostics to authenticated users and kept public readiness failures minimal.
- Added explicit request, note, and description size limits plus `no-store` caching rules for sensitive API responses.
- Made Argon2id explicit in code and removed unused configuration flags that implied unsupported cryptographic behavior.
- Changed startup backups to run only before pending migrations, use restrictive permissions, and enforce retention.
- Updated all project, API, web, Docker, Compose, release, and TrueNAS image markers to `0.1.7-alpha`.
- Made English the primary, default, canonical, and fallback interface language.
- Migrated initial setup, login, navigation, topbar menus, global search, footer, loading states, and Settings to translation keys.
- Migrated System status and dependency health messages to the English/Spanish translation system.
- Made user language preferences follow authenticated accounts across sessions and devices while retaining browser-local fallback behavior.
- Documented the translation contribution workflow and the current incremental translation scope.

### Fixed

- Decoupled browser-local settings from account language persistence so local preferences still save when the API is unavailable.
- Restored the persisted account language when a remote language update fails, preventing selector, interface, and storage state from diverging.
- Aligned frontend, API, database, and migration locale-code capacity at 64 characters for community-provided locale files.
- Made readiness depend only on required health checks so optional integrations cannot incorrectly degrade the application.
- Corrected active public and TrueNAS checklists that still referenced the project's former license model.
- Corrected the GHCR workflow OCI description so published images identify AE NetScope as open source software.
- Strengthened fallback tests so they verify a genuinely missing translation key, not only an unsupported locale.

### Verified

- API and web test suites pass.
- Translation-specific tests pass.
- Ruff, ESLint, the production web build, Alembic upgrade/check, dependency audit, secret scan, and tracked-artifact checks pass.

## v0.1.6-alpha - 2026-07-07

### Added

- Added a dedicated passive Topology view with expandable subnet cards, VLAN context, linked devices, linked IP records, unassigned-IP visibility, and navigation into the real inventory records.
- Added Dashboard and Topology frontend tests for summary rendering, empty states, navigation callbacks, and expand/collapse behavior.
- Added version-alignment tests across `VERSION`, root `package.json`, `web/package.json`, and `api/pyproject.toml`.
- Added cached GitHub release checks for `/api/version/updates`, including graceful fallback when GitHub cannot be reached.
- Added Docker and TrueNAS smoke checklists to the README.
- Added CI migration validation with Alembic `upgrade head` and `alembic check`.

### Changed

- Updated all project version markers to `0.1.6-alpha`.
- Improved Dashboard recent-activity layout so long audit entries do not overlap.
- Improved the subnet map into a more useful topology workflow while keeping it passive.
- Hardened automatic Docker update execution by validating release tags and running commands without shell execution.
- Made CI coverage artifacts and test summaries more tolerant when a failing step prevents report files from being generated.
- Documented safer Docker update behavior and warned against destructive `docker compose down -v` usage.
- Kept TrueNAS installs on the TrueNAS-managed update path instead of in-app automatic updates.

### Fixed

- Fixed version/update tests that previously treated the installed release as a future update candidate.
- Fixed session-refresh behavior for Docker/TrueNAS HTTP installs by keeping secure-cookie behavior environment-aware.
- Fixed CSV export hardening for spreadsheet-formula values.
- Fixed permission/session hardening around forced password changes and password-change session revocation.

### Verified

- API test suite passes.
- Web test suite passes.
- Frontend production build passes.
- Web and API coverage runs pass.
- Secret scan, tracked-artifact check, npm audit, pip-audit, Ruff, ESLint, and Alembic checks pass.

## v0.1.5-alpha - 2026-06-29

### Added

- Added a dedicated Profile view for account email changes, password-change access, role visibility, and active permission review.
- Added keyboard-friendly global search behavior with `Ctrl K`, `Escape`, arrow navigation, and `Enter` selection.
- Added search coverage for hardware metadata, technical notes, audit events, users, and app sections.

### Changed

- Unified backups, JSON restore, and CSV exports into a single Datos workflow.
- Removed the duplicate Respaldos frontend view in favor of the unified Datos section.
- Updated dashboard links so recent devices and audit entries open the specific target context.
- Simplified Settings so it only handles local interface preferences and the Early Public Preview notice.
- Kept version/release checks in the dedicated Actualizaciones view.
- Reworked user-management row actions into a compact actions menu.
- Improved the footer so Documentation opens the public README and Support opens the internal support page.

### Verified

- Frontend production build passes.
- Frontend test suite passes.

## v0.1.4-alpha - 2026-06-25

### Added

- Redis password support through `REDIS_PASSWORD` for production and TrueNAS deployments.
- Initial TrueNAS Apps community package staging under `truenas/ix-dev/community/ae-netscope`.
- TrueNAS app metadata, questions, image values, Docker Compose template, generated library compatibility, and basic test values.

### Changed

- Updated local production compose to run Redis with password authentication.
- Updated GHCR image references and internal project version to `0.1.4-alpha`.
- Updated TrueNAS packaging to target AE NetScope `v0.1.4-alpha`.
- Updated TrueNAS submission checklist with current packaging and validation status.

### Verified

- API test suite passes.
- TrueNAS app YAML validates statically.
- TrueNAS render path was validated in the official validation container for the staged app package.

### Status

- Early public preview.
- Not production ready.
- Intended for TrueNAS, homelab, review, and controlled non-sensitive trial environments.

## v0.1.3-alpha - 2026-06-25

### Added

- Initial production container packaging with Dockerfile, compose stack, PostgreSQL, Redis, startup migrations, OCI labels, configurable non-root UID/GID, and one-port API/web serving.
- Static web serving from FastAPI for container deployments, including SPA fallback routing.
- PostgreSQL 18 compatible compose volume layout.
- Alembic sync migrations through `psycopg` for production PostgreSQL migration runs.
- API test coverage for the production static web mount.
- README production container preview instructions for local compose validation and GHCR image building.

### Changed

- Updated vulnerable web and API dependency ranges so release hardening audits pass cleanly.
- Production cookie and HSTS defaults remain secure by default while allowing explicit environment overrides for controlled HTTP container previews.
- Isolated Redis/rate-limit behavior in API tests so local Redis state cannot cause flaky 429 responses.
- Updated TrueNAS checklist with verified container, PostgreSQL, Redis, healthcheck, migration, and persistence progress.

### Verified

- Docker image builds successfully.
- `docker compose up --build` starts AE NetScope, PostgreSQL, and Redis.
- `/api/health/live`, `/api/health/status`, `/api/version`, and the web UI respond through the container.
- PostgreSQL data persists after container restart.

### Status

- Early public preview.
- Container path is now validated locally.
- Not production ready.
- Intended for homelab, review, and controlled non-sensitive trial environments.

## v0.1.2-alpha - 2026-06-15

### Added

- Source-available proprietary license alignment across public project documentation.
- Import preview for JSON inventory backups before replacing current data.
- Stronger backup validation for duplicate records and broken VLAN, network, interface, device, IP, and service references.
- Automatic pre-restore backup returned by the API and downloaded from the web UI.
- Production hardening with security headers, production-secure cookies, HSTS controls, and import size limits.
- Dedicated update page with installed version, latest GitHub release, status, release link, and upgrade checklist.
- Alembic migration tests for single-head history and clean upgrade to `head`.
- README production guidance for backup/restore policy and SQLite local to PostgreSQL production migration.

### Changed

- Documentation and release materials aligned with the source-available proprietary license.

### Status

- Early public preview.
- Potentially usable for controlled testing with non-sensitive data.
- Not production ready.
- Intended for homelab, review, and limited trial environments.

## v0.1.1-alpha - 2026-06-03

### Added

- Internal version source, API version endpoint, installed-version display, and GitHub release update check.
- System status view with API, database, Redis, environment, release channel, and last-check details.
- Account email change flow with current-password confirmation and audit logging.

### Status

- Early public preview.
- Not production ready.
- Intended for testing, feedback, and controlled non-sensitive environments only.

## v0.1.0-alpha - 2026-06-03

### Added

- Initial public alpha of AE NetScope.
- FastAPI backend with session authentication, CSRF protection, roles, permissions, audit events, health checks, Redis-backed rate limiting, and setup flow for the first admin.
- React/Vite frontend with dashboard, login, user management, roles and permissions, settings, support, backups, technical notes, and inventory views.
- LAN inventory management for devices, IPs/MACs, subnets, VLANs, services, and hardware metadata.
- JSON/CSV export and JSON restore for inventory backups.
- Test coverage for API and frontend, CI workflow, coverage reports, dependency audits, secret scanning, and tracked-artifact checks.
- Public project documents: README, license, contributing guide, code of conduct, security policy, support policy, issue templates, and pull request template.

### Status

- Early public preview.
- Not production ready.
- Intended for testing, feedback, and controlled non-sensitive environments only.
