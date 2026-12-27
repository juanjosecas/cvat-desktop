// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const readline = require('node:readline');
const {
    app, BrowserWindow, dialog, ipcMain, session, shell,
} = require('electron');

const REPOSITORY_ROOT = path.resolve(__dirname, '../..');
const PYTHON = process.env.CVAT_DESKTOP_PYTHON ?? path.join(REPOSITORY_ROOT, '.env-desktop/bin/python');
const SPLASH_PAGE = path.join(__dirname, 'splash.html');
const MAX_ERROR_DETAILS_LENGTH = 2000;
const WINDOW_OPTIONS = {
    width: 1440,
    height: 900,
    autoHideMenuBar: true,
    webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        preload: path.join(__dirname, 'preload.js'),
    },
};

let backend = null;
let backendExited = null;
let quitting = false;

/** Opens the backend log of this launch. The log of the previous launch is kept next to it. */
function openBackendLog() {
    const logFile = path.join(app.getPath('logs'), 'backend.log');
    fs.mkdirSync(path.dirname(logFile), { recursive: true });
    if (fs.existsSync(logFile)) {
        fs.renameSync(logFile, `${logFile}.old`);
    }
    return fs.createWriteStream(logFile);
}

/** Starts the backend. Resolves with the URL that opens an authorized session. */
function startBackend() {
    return new Promise((resolve, reject) => {
        const log = openBackendLog();
        let errorOutput = '';

        backend = spawn(PYTHON, [path.join(REPOSITORY_ROOT, 'manage.py'), 'rundesktop'], {
            cwd: REPOSITORY_ROOT,
            env: { ...process.env, DJANGO_SETTINGS_MODULE: 'cvat.settings.desktop' },
            stdio: ['pipe', 'pipe', 'pipe'],
        });
        backendExited = new Promise((resolveExit) => {
            backend.once('error', resolveExit);
            backend.once('exit', resolveExit);
        });

        backend.stderr.on('data', (data) => {
            log.write(data);
            errorOutput = (errorOutput + data).slice(-MAX_ERROR_DETAILS_LENGTH);
        });
        readline.createInterface({ input: backend.stdout }).once('line', (line) => resolve(JSON.parse(line).url));

        backend.once('error', reject);
        backend.once('exit', (code) => {
            const error = new Error(`The backend exited with code ${code}\n\n${errorOutput}`);
            reject(error);
            if (!quitting) {
                dialog.showErrorBox('CVAT has stopped', error.message);
                app.quit();
            }
        });
    });
}

/** The backend stops its own child processes and exits when its stdin is closed */
async function stopBackend() {
    if (backend) {
        backend.stdin.end();
        await backendExited;
    }
}

/** Keeps the application offline: pages may only access the local backend */
function blockRemoteRequests(origin) {
    session.defaultSession.webRequest.onBeforeRequest(
        { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] },
        ({ url }, callback) => callback({ cancel: new URL(url).origin !== origin }),
    );
}

/** Lets the pages of the application ask for a path. Only the path is returned, not the contents. */
function handlePathRequests(origin) {
    ipcMain.handle('choose-path', async (event, kind, defaultName) => {
        const window = BrowserWindow.fromWebContents(event.sender);
        if (!window || !event.senderFrame || new URL(event.senderFrame.url).origin !== origin) {
            return null;
        }
        if (kind === 'save') {
            const { canceled, filePath } = await dialog.showSaveDialog(window, {
                defaultPath: typeof defaultName === 'string' ? path.basename(defaultName) : undefined,
                filters: [{ name: 'ZIP archive', extensions: ['zip'] }],
            });
            return canceled ? null : filePath;
        }
        const { canceled, filePaths } = await dialog.showOpenDialog(window, {
            properties: [kind === 'directory' ? 'openDirectory' : 'openFile'],
        });
        return canceled ? null : filePaths[0];
    });
}

function setUpWindow(window, origin) {
    const { webContents } = window;

    webContents.setWindowOpenHandler(({ url }) => {
        const { origin: targetOrigin, protocol } = new URL(url);
        if (targetOrigin === origin) {
            return { action: 'allow', overrideBrowserWindowOptions: WINDOW_OPTIONS };
        }
        if (['http:', 'https:'].includes(protocol)) {
            shell.openExternal(url);
        }
        return { action: 'deny' };
    });
    webContents.on('did-create-window', (child) => setUpWindow(child, origin));

    webContents.on('will-navigate', (event) => {
        if (new URL(event.url).origin !== origin) {
            event.preventDefault();
        }
    });

    // The annotation page prevents unloading while there are unsaved changes.
    // Unlike browsers, Electron does not ask the user what to do.
    webContents.on('will-prevent-unload', (event) => {
        const choice = dialog.showMessageBoxSync(window, {
            type: 'question',
            message: 'There are unsaved changes',
            detail: 'Unsaved annotations will be lost if you leave this page.',
            buttons: ['Stay', 'Leave'],
            defaultId: 0,
            cancelId: 0,
        });
        if (choice === 1) {
            event.preventDefault();
        }
    });
}

async function main() {
    const window = new BrowserWindow(WINDOW_OPTIONS);
    const [url] = await Promise.all([startBackend(), window.loadFile(SPLASH_PAGE)]);
    const { origin } = new URL(url);

    blockRemoteRequests(origin);
    handlePathRequests(origin);
    setUpWindow(window, origin);
    await window.loadURL(url).catch((error) => {
        // Another navigation, such as a page reload, has replaced this one
        if (error.code !== 'ERR_ABORTED') {
            throw error;
        }
    });
}

if (app.requestSingleInstanceLock()) {
    app.on('second-instance', () => {
        const [window] = BrowserWindow.getAllWindows();
        if (window?.isMinimized()) window.restore();
        window?.focus();
    });
    app.on('window-all-closed', () => app.quit());
    app.on('will-quit', (event) => {
        if (!quitting) {
            quitting = true;
            event.preventDefault();
            stopBackend().finally(() => app.quit());
        }
    });
    app.whenReady().then(main).catch((error) => {
        // An unexpected backend exit is already reported
        if (backend?.exitCode === null) {
            dialog.showErrorBox('CVAT could not start', String(error));
        }
        app.quit();
    });
} else {
    app.quit();
}
