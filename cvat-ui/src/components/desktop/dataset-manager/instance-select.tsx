// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useEffect, useState } from 'react';
import Select from 'antd/lib/select';
import notification from 'antd/lib/notification';

import { getCore } from 'cvat-core-wrapper';

const core = getCore();
const PAGE_SIZE = 20;
const SEARCH_DELAY = 300; // ms

export interface InstanceRef {
    type: 'project' | 'task';
    id: number;
}

interface Props {
    type: InstanceRef['type'];
    value: number | null;
    onChange: (id: number) => void;
}

/** Selects a project or a task by name. The recently changed ones are listed first. */
function InstanceSelect({ type, value, onChange }: Readonly<Props>): JSX.Element {
    const [search, setSearch] = useState('');
    const [options, setOptions] = useState<{ value: number; label: string }[]>([]);

    useEffect(() => {
        let mounted = true;
        const timeout = setTimeout(async () => {
            const query = {
                page: 1, pageSize: PAGE_SIZE, sort: '-updated_date', ...(search ? { search } : {}),
            };
            try {
                const found = type === 'project' ? await core.projects.get(query) : await core.tasks.get(query);
                const isSelectedMissing = !search && value !== null && !found.some(({ id }) => id === value);
                if (isSelectedMissing) {
                    const selected = type === 'project' ?
                        await core.projects.get({ id: value }) : await core.tasks.get({ id: value });
                    found.unshift(...(selected as any[]));
                }
                if (mounted) {
                    setOptions([...found].map(({ id, name }) => ({ value: id as number, label: `${name} (#${id})` })));
                }
            } catch (error) {
                notification.error({ message: 'Could not load the list', description: String(error) });
            }
        }, search ? SEARCH_DELAY : 0);
        return () => {
            mounted = false;
            clearTimeout(timeout);
        };
    }, [type, search]);

    return (
        <Select
            showSearch
            filterOption={false}
            className='cvat-dataset-manager-instance'
            placeholder={type === 'project' ? 'Select a project' : 'Select a task'}
            value={value}
            options={options}
            onSearch={setSearch}
            onChange={onChange}
        />
    );
}

export default React.memo(InstanceSelect);
