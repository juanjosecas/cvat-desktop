# Roadmap

1. **Desktop runtime** (done). One command opens a window. Images and videos can be annotated offline.
   No processes remain after closing.
2. **Single-user UI** (done). Organization, account, webhook and assignee controls are hidden,
   Remote requests are blocked. The backend log is saved.
   **Simplified workflow** (done). Home page, quick annotation, project wizard with templates, project browser.
   The original interface stays available as *Advanced CVAT*.
3. **Local files**. Open files and folders through native dialogs without copying them, based on the
   existing share mechanism. *Accepted when* a folder of images and a video can be annotated in place,
   and missing files are reported.
4. **Data safety**. Database backup before migrations, autosave enabled by default, recovery of
   unsaved changes after a crash. *Accepted when* killing any process loses at most one autosave interval.
5. **Packaging**. AppImage/RPM for Fedora, DEB for Ubuntu, with bundled Python, Redis and UI.
   *Accepted when* it runs on clean Fedora and Ubuntu systems without development tools.
6. **Format coverage** (done). A capability table for all 2D formats, verified by round-trip tests, and
   adapters for the missing formats.
   Left: checks in the third-party applications, 3D and audio formats.
7. **Import/export manager and CLI** (done). Preview, class mapping, loss reports, strict mode, headless conversion.
8. **Portable project format**. Versioned directory and archive formats.
9. **Local inference**. LibreYOLO detection, instance segmentation and classification models are supported.
   Left: pose and oriented boxes, interactive segmentation, trackers, installation from the UI.
10. **Windows**. Needs replacements for `fork`-based RQ workers, `prctl`, `flock`, Unix sockets and the Redis binary.
