// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import { useSelector } from 'react-redux';

import { CombinedState } from 'reducers';

/** Renders its children unless the server is configured for a single user */
function MultiUserOnly({ children }: Readonly<React.PropsWithChildren>): JSX.Element | null {
    const isSingleUser = useSelector((state: CombinedState) => state.plugins.list.SINGLE_USER);
    return isSingleUser ? null : <>{children}</>;
}

export default React.memo(MultiUserOnly);
