// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('cvatDesktop', {
    /** Resolves with the path selected by the user, or null. The kind is "file", "directory" or "save". */
    choosePath: (kind, defaultName) => ipcRenderer.invoke('choose-path', kind, defaultName),
});
