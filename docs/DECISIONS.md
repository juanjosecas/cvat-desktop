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

## 7. Templates are stored in the UI

An annotation template only changes defaults of the interface, so it does not need a database migration.
A project without a stored template, for example a restored backup, uses *Custom*,
and the template can be changed in the project browser.

## 8. LibreYOLO is optional and has no service

The `LAMBDA_GATEWAY_CLASS` setting selects the source of functions for the existing automatic annotation API
and UI. The desktop gateway runs LibreYOLO in the backend process that handles the request.
It is not in `requirements.txt`, because it needs PyTorch (about 800 MB installed, CPU version).
Class names are read in a separate process and cached, so listing the models does not load PyTorch.

## 9. No retries of failed local imports and exports

The server repeats failed imports after 10, 20 and 30 seconds, and exports after 60 seconds, up to 5 times.
On the desktop this only delayed the message about an invalid file.

## 10. Existing adapters run without a project

An adapter expects the data of a project or a task. `DatasetInstance` replaces it with a dataset, so files are converted
with the same code that exports projects, instead of a second implementation of 29 formats.
"CVAT for video" needs track keyframes, which datasets do not have, so it is refused.

## 11. Losses are measured, not documented by hand

Adapters drop unsupported annotations silently. `capabilities.py` lists what survives a round trip, and the tests repeat
the measurement. This found that a project import lost ellipses and masks in CVAT XML, and masks in Open Images.
Both are fixed.

## 12. Optional format packages

Only `zarr`, `tifffile` and `roifile` are additional, and are imported when used. HDF5, Parquet and NumPy use packages
that CVAT already requires. TFRecord files are written with `protobuf` instead of TensorFlow.
