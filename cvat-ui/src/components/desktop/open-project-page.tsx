// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React, { useState } from 'react';
import Input from 'antd/lib/input';
import Title from 'antd/lib/typography/Title';

import ProjectList from './project-list';

const PAGE_SIZE = 12;

function OpenProjectPage(): JSX.Element {
    const [search, setSearch] = useState('');

    return (
        <div className='cvat-desktop-page cvat-desktop-open-project-page'>
            <Title level={3}>Projects</Title>
            <Input.Search allowClear placeholder='Search projects' onSearch={setSearch} />
            <ProjectList pageSize={PAGE_SIZE} search={search} showPagination />
        </div>
    );
}

export default React.memo(OpenProjectPage);
