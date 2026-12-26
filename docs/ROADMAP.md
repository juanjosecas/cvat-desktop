# Roadmap

1. **Desktop runtime** (done). One command opens a window. Images and videos can be annotated offline.
   No processes remain after closing.
2. **Offline and single-user UI**. No remote fonts or links required to work. Assignee fields,
   Cloud Storages and Models pages hidden when unavailable. Startup and backend logs saved to a file.
   *Accepted when* the UI makes no remote requests and shows no control that cannot work.
3. **Local files**. Open files and folders through native dialogs without copying them, based on the
   existing share mechanism. *Accepted when* a folder of images and a video can be annotated in place,
   and missing files are reported.
4. **Data safety**. Database backup before migrations, autosave enabled by default, recovery of
   unsaved changes after a crash. *Accepted when* killing any process loses at most one autosave interval.
5. **Packaging**. AppImage/RPM for Fedora, DEB for Ubuntu, with bundled Python, Redis and UI.
   *Accepted when* it runs on clean Fedora and Ubuntu systems without development tools.
6. **Format coverage**. Tests for each existing format, then a shared adapter registry for the missing
   ones, starting with scientific imaging. *Accepted when* every row of `FORMATS.md` states its test.
7. **Import/export manager and CLI**. Preview, class mapping, loss reports, strict mode, headless conversion.
8. **Portable project format**. Versioned directory and archive formats.
9. **Local inference**. Optional replacement for Nuclio functions.
10. **Windows**. Needs replacements for `fork`-based RQ workers, `prctl`, `flock`, Unix sockets and the Redis binary.
