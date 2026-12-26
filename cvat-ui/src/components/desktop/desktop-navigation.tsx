// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import { useSelector } from 'react-redux';
import { useHistory, useLocation } from 'react-router';
import Button from 'antd/lib/button';

import { CombinedState } from 'reducers';
import { setAdvancedMode } from './advanced-mode';

function DesktopNavigation(): JSX.Element {
    const history = useHistory();
    const { pathname } = useLocation();
    const hasModels = useSelector((state: CombinedState) => state.models.totalCount > 0);

    const items = [
        { title: 'Home', path: '/home' },
        { title: 'Quick Annotation', path: '/quick-annotation' },
        { title: 'New Project', path: '/new-project' },
        { title: 'Open Project', path: '/open-project' },
        ...(hasModels ? [{ title: 'Models', path: '/models' }] : []),
    ];

    return (
        <>
            {items.map(({ title, path }) => (
                <Button
                    key={path}
                    type='link'
                    href={path}
                    className={`cvat-header-button${pathname === path ? ' cvat-active-header-button' : ''}`}
                    onClick={(event: React.MouseEvent): void => {
                        event.preventDefault();
                        history.push(path);
                    }}
                >
                    {title}
                </Button>
            ))}
            <Button
                type='link'
                className='cvat-header-button cvat-desktop-advanced-mode-button'
                onClick={() => {
                    setAdvancedMode(true);
                    history.push('/tasks');
                }}
            >
                Advanced CVAT
            </Button>
        </>
    );
}

export default React.memo(DesktopNavigation);
