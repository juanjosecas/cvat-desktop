// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Button from 'antd/lib/button';
import Input from 'antd/lib/input';

type PathKind = 'file' | 'directory' | 'save';

declare global {
    interface Window {
        /** Provided by the desktop shell, see cvat-desktop/src/preload.js */
        cvatDesktop?: { choosePath: (kind: PathKind, defaultName?: string) => Promise<string | null> };
    }
}

const BUTTON_TITLES: Record<PathKind, string> = {
    file: 'Choose File',
    directory: 'Choose Folder',
    save: 'Choose File',
};

interface Props {
    value: string;
    onChange: (value: string) => void;
    kinds: PathKind[];
    placeholder: string;
    defaultName?: string;
}

/** A path on this computer. It can be typed, or selected in a native dialog. */
function PathInput(props: Readonly<Props>): JSX.Element {
    const {
        value, onChange, kinds, placeholder, defaultName,
    } = props;

    const choose = async (kind: PathKind): Promise<void> => {
        const path = await window.cvatDesktop?.choosePath(kind, defaultName);
        if (path) {
            onChange(path);
        }
    };

    return (
        <div className='cvat-dataset-manager-path'>
            <Input
                value={value}
                placeholder={placeholder}
                onChange={(event) => onChange(event.target.value)}
            />
            {window.cvatDesktop && kinds.map((kind) => (
                <Button key={kind} onClick={() => choose(kind)}>{BUTTON_TITLES[kind]}</Button>
            ))}
        </div>
    );
}

export default React.memo(PathInput);
