# Instructions for AI agents — CVAT Desktop

Before writing or reviewing code, read:
site/content/en/docs/contributing/engineering-guidelines.md

These guidelines apply unless explicitly overridden by the
desktop architecture requirements below.

## Project objective

Transform CVAT into a standalone, offline-first, single-user
desktop application with minimal operational complexity.

- Preserve existing annotation capabilities.
- Reuse CVAT UI, canvas, core and processing components.
- Minimize external services and dependencies.
- Remove Docker as a final runtime requirement.
- Automate startup, initialization and shutdown.
- Prioritize Linux (Fedora and Ubuntu), then Windows.
- Preserve dataset interoperability and annotation accuracy.

## Architecture

- Prefer incremental refactoring over rewrites.
- Preserve the existing frontend and backend where practical.
- Evaluate Tauri and Electron before selecting a desktop shell.
- Evaluate SQLite before replacing PostgreSQL.
- Replace external queues with local processing when feasible.
- Remove multi-user infrastructure progressively.
- Keep cloud integrations optional.
- Preserve existing import/export implementations.
- Do not expose local services publicly.
- Do not introduce new services without demonstrated need.
- Keep the application executable after each development stage.

Architecture decisions must follow repository inspection,
dependency analysis and functional testing.

## Evidence and verification

- Claim only what has been checked.
- Distinguish verified facts from assumptions.
- Verify library APIs and version compatibility.
- Explain technical decisions using evidence.
- Never fabricate execution results, benchmarks or tests.
- Test changes against the actual runtime and database.
- Test both migration directions when applicable.
- Report untested functionality and unresolved failures.

## Scope and autonomy

- Desktop conversion authorizes necessary architectural changes.
- Resolve routine technical decisions autonomously.
- Ask only when blocked or facing destructive or irreversible changes.
- Do not implement unrelated features.
- Read neighboring code and existing abstractions before editing.
- Extend existing implementations instead of duplicating them.
- Preserve user changes and functional behavior.
- Update affected documentation.
- Do not add speculative compatibility layers.

## Annotation and dataset interoperability

Audit all existing import/export formats and Datumaro integrations.
Preserve existing adapters and extend them where necessary.
Do not duplicate working format implementations.

Support import and export for the following formats whenever
technically applicable:

### General computer vision

- CVAT XML (images and videos)
- CVAT native project backups
- COCO JSON
- COCO Keypoints
- COCO Panoptic
- COCO Instances
- Pascal VOC XML
- Datumaro
- LabelMe JSON
- Label Studio JSON
- VIA (VGG Image Annotator)
- Supervisely
- Open Images
- TFRecord
- FiftyOne-compatible datasets

### YOLO ecosystem

- YOLO Darknet
- Ultralytics YOLO Detection
- Ultralytics YOLO Segmentation
- Ultralytics YOLO Pose
- Ultralytics YOLO OBB
- Ultralytics YOLO Classification
- Dataset YAML generation
- Configurable train/validation/test directory structure

### Video and object tracking

- MOTChallenge
- MOTS
- KITTI
- BDD100K
- Video annotations with persistent track IDs
- Frame-by-frame JSON and CSV
- Track trajectories as CSV and Parquet

### Segmentation

- Binary PNG masks
- Indexed PNG masks
- Semantic segmentation masks
- Instance segmentation masks
- Panoptic segmentation masks
- TIFF masks
- COCO RLE
- Polygon-based annotations
- NumPy arrays (NPY/NPZ)

### Scientific imaging

- ImageJ/Fiji ROI and ROI ZIP
- QuPath-compatible GeoJSON
- GeoJSON polygons and points
- TIFF/OME-TIFF annotation masks
- HDF5 annotation datasets
- Zarr annotation arrays
- Napari-compatible labels, points and shapes
- CSV/TSV coordinate tables
- Parquet annotation tables

### Native portable format

Implement a versioned, documented desktop project format containing:

- Project metadata
- Class definitions and attributes
- Annotation geometry
- Object and track identifiers
- Media references
- Frame indices and timestamps
- Application settings
- Optional embedded media

Support directory-based projects and compressed portable archives.

### Import/export architecture

- Reuse Datumaro and existing CVAT adapters.
- Implement missing formats through a shared adapter interface.
- Maintain a canonical internal annotation representation.
- Register format capabilities in a centralized registry.
- Separate import, export and conversion logic from UI components.
- Avoid mandatory dependencies for optional formats.
- Load optional format dependencies on demand.
- Allow batch conversion without opening the graphical interface.
- Provide CLI access to import/export functionality.

### Import/export interface

Provide a unified graphical import/export manager with:

- Format selection and automatic detection.
- Annotation type compatibility indicators.
- Import preview.
- Class mapping and remapping.
- Coordinate convention selection where applicable.
- Media inclusion or exclusion.
- Export of selected images, frames, objects or classes.
- Dataset splitting with reproducible random seeds.
- Configurable output directory and compression.
- Progress reporting and cancellation.
- Conversion warnings and validation reports.

### Data integrity

Preserve whenever supported:

- Image dimensions and coordinate systems.
- Class IDs, names and attributes.
- Bounding boxes and rotated bounding boxes.
- Polygon geometry, including holes and multipart objects.
- Masks and instance identifiers.
- Keypoints and visibility flags.
- Track IDs, frame indices and timestamps.
- Occlusion and interpolation metadata.
- Scientific image axes and calibration metadata.
- Physical units and spatial transformations.

Never silently discard unsupported annotation properties.

Report lossy conversions before export.
Allow strict mode to reject incompatible conversions.

Validate coordinates, dimensions, class mappings, mask values,
track consistency and missing media references.

### Testing

For each supported format:

- Document import/export capabilities.
- Use minimal representative test datasets.
- Test import and export independently.
- Test round-trip conversion where representable.
- Verify geometry within defined numerical tolerances.
- Verify class mappings and object identifiers.
- Detect and report unsupported properties.
- Test malformed inputs and missing files.
- Record format and schema versions.

Maintain a format compatibility matrix in:

docs/FORMATS.md

Distinguish existing, implemented, partially supported,
planned and unsupported formats.

Never claim format support without passing relevant tests.


## Desktop requirements

- Native application window.
- Single-command startup.
- Automated dependency initialization.
- Local project management.
- Local image and video access.
- Persistent annotations and application settings.
- Autosave and crash recovery.
- Portable project export/import.
- Optional local CPU/GPU inference.
- Complete shutdown of owned auxiliary processes.
- No mandatory external accounts or cloud services.
- No manual server administration for end users.

## Context and token efficiency

- Use rg, git grep and git ls-files for targeted discovery.
- Inspect directory structure before reading source files.
- Read relevant functions and line ranges only.
- Exclude node_modules, caches, build outputs and binaries.
- Avoid exhaustive repository scans.
- Do not repeatedly read unchanged files.
- Limit command output and logs.
- Inspect failures using targeted excerpts.
- Do not reproduce existing code in chat.
- Apply focused patches rather than rewriting entire files.
- Avoid verbose plans, summaries and progress narration.
- Do not create redundant documentation.
- Run targeted tests before expensive test suites.
- Reuse previous verified findings unless affected by changes.

## Implementation workflow

1. Read STATUS.md if present.
2. Identify the current task and acceptance criteria.
3. Inspect only relevant code and dependencies.
4. Implement the smallest coherent change.
5. Run targeted tests.
6. Review the diff.
7. Update project state.
8. Commit the verified change.

Continue through approved roadmap tasks without repeatedly
requesting confirmation.

Stop only for genuine blockers, destructive operations,
irreversible decisions or missing essential information.

## Persistent project context

Maintain these concise files:

- STATUS.md: current state, blockers and next task.
- docs/ARCHITECTURE.md: components and dependencies.
- docs/ROADMAP.md: ordered tasks and acceptance criteria.
- docs/DECISIONS.md: architectural decisions and evidence.

Create them if missing.

Update only information affected by the current change.
Do not duplicate information between files.
Keep STATUS.md under 100 lines whenever practical.

## Code quality and self-review

Before reporting completion, verify:

- Every added line has a reason.
- No dead code or unnecessary fallbacks.
- Existing abstractions are reused.
- Replaced abstractions have migrated callers.
- Comments and docstrings are accurate and necessary.
- Comments explain code, not conversations or edit history.
- Named constants and enums replace magic values.
- Impossible states fail explicitly.
- Added or modified Python functions have type hints.
- TypeScript changes preserve type safety.
- Tests exercise public interfaces.
- Existing annotation behavior remains functional.
- Errors do not silently corrupt project data.
- Application shutdown leaves no orphaned owned processes.

## Performance

Measure rather than assume.

Track when relevant:

- Startup time.
- Idle and peak RAM.
- Number of runtime processes.
- Installation size.
- Image and video loading latency.
- Annotation responsiveness.
- CPU/GPU utilization.

Avoid premature optimization.
Do not sacrifice annotation correctness for performance.

## Git

- Use main as the only permanent branch of this project.
- Use desktop/<task-name> for temporary task branches and delete them once merged.
- This repository is independent of cvat-ai/cvat. It is based on upstream commit
  69f7f5a2f00daef27388ee6ac0a17fb55fdfe305.
- Use the PR base when working on an existing PR.
- Review the complete diff against the target branch.
- Do not commit unrelated user changes.
- Split commits by logical change.
- Commit refactoring before dependent features.
- Commit generated files after their sources.
- Do not push, amend, force-push or rebase without permission.
- Use a separate worktree when isolation is required.

## Completion criteria

A task is complete only when:

- Implementation exists in the repository.
- Relevant tests have been executed.
- The diff has been reviewed.
- Documentation is current.
- Remaining limitations are recorded.
- The next task is identifiable.

Report only:

- Changes implemented.
- Tests and results.
- Remaining blockers.
- Next task.
