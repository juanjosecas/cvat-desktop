// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Checkbox from 'antd/lib/checkbox';
import Input from 'antd/lib/input';
import Text from 'antd/lib/typography/Text';

type Mapping = Record<string, string | null>;

interface Props {
    /** The number of annotations of each class */
    labels: Record<string, number>;
    value: Mapping;
    onChange: (mapping: Mapping) => void;
}

/** Renames, merges and excludes classes. The mapping only contains the changed classes. */
function ClassMapping({ labels, value, onChange }: Readonly<Props>): JSX.Element {
    const update = (label: string, name: string | null): void => {
        const { [label]: _, ...others } = value;
        onChange(name === label ? others : { ...others, [label]: name });
    };

    return (
        <div className='cvat-dataset-manager-classes'>
            {Object.entries(labels).map(([label, count]) => {
                const name = label in value ? value[label] : label;
                return (
                    <React.Fragment key={label}>
                        <Checkbox
                            checked={name !== null}
                            onChange={({ target }) => update(label, target.checked ? label : null)}
                        >
                            {label}
                        </Checkbox>
                        <Text type='secondary'>{count}</Text>
                        <Input
                            size='small'
                            disabled={name === null}
                            value={name ?? ''}
                            status={name === '' ? 'error' : undefined}
                            onChange={({ target }) => update(label, target.value)}
                        />
                    </React.Fragment>
                );
            })}
        </div>
    );
}

export default React.memo(ClassMapping);
