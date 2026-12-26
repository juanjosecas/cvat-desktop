# Architectural decisions

## 1. Electron as the desktop shell

`cvat-ui/package.json` supports Chrome >= 99 and Firefox >= 110. Tauri uses WebKitGTK on Linux,
which is not in that list, so the canvas, WASM decoders and workers would need separate validation.
Electron ships the supported engine on all platforms. The cost is a larger installation.
Tauri was rejected based on the support list, it was not prototyped.

## 2. SQLite instead of PostgreSQL

All migrations apply. Measured through the REST API on one development machine, in a task with 12 images:

| Operation, 40,000 rectangles             | Time    |
| ---------------------------------------- | ------- |
| Save                                     | 3.5-3.9 s |
| Read                                     | 0.9-1.2 s |
| COCO export                              | 2.9-3.2 s |
| Longest save in another task during the export | 0.06 s |

- Write transactions use `IMMEDIATE` mode, because the timeout does not apply when
  a deferred transaction is upgraded to a write one.
- Read snapshots (`transaction_with_repeatable_read`) are deferred. With `IMMEDIATE`,
  the longest save during the export took 2.49 s.
- `select_for_update` has no effect in SQLite. `IMMEDIATE` transactions already serialize writers.

## 3. Redis stays, as a private child process

RQ, job metadata, distributed locks and request tracking depend on Redis in most backend apps.
Replacing it now would be a rewrite. The process uses about 5 MB of memory and has no TCP port.
The binary comes from the `redislite` wheel (Redis 6.2), whose binary packages only support Linux x86_64.

## 4. No Open Policy Agent

The Rego policies of all installed apps allow administrators every action, except for the access token
plugins, which restrict tokens. The desktop has one user, an administrator.
Decisions are made in `OpenPolicyAgentPermission`. Users without the admin role are denied.
Token and password authentication are disabled, because read-only tokens rely on the policies.

## 5. Fixed preferred port

The UI keeps its settings in the browser storage, which is bound to the origin, including the port.
A random port would lose them. If port 42817 is occupied, another one is used for that launch,
with default UI settings.

## 6. Server deployment is kept

The desktop is an additional settings module and app. Shared code changes are small and default to
the server behavior, so upstream changes can still be merged.
