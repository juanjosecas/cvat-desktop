// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Select from 'antd/lib/select';
import Tag from 'antd/lib/tag';
import Text from 'antd/lib/typography/Text';

import {
    DatasetSummary, FormatInfo, Kind, KIND_TITLES,
} from './interchange';

interface Props {
    formats: FormatInfo[];
    value: string | null;
    onChange: (name: string) => void;
    /** The kinds of annotations in the dataset, if they are known */
    kinds?: DatasetSummary['kinds'];
}

function KindTag({ kind, format }: Readonly<{ kind: Kind; format: FormatInfo }>): JSX.Element {
    const target = format.kinds[kind];
    if (!target) {
        return <Tag color='error'>{`${KIND_TITLES[kind]}: lost`}</Tag>;
    }
    return target === kind ?
        <Tag color='success'>{KIND_TITLES[kind]}</Tag> :
        <Tag color='warning'>{`${KIND_TITLES[kind]} → ${KIND_TITLES[target].toLowerCase()}`}</Tag>;
}

/** Selects an export format and shows what happens to each kind of annotation */
function FormatSelect(props: Readonly<Props>): JSX.Element {
    const {
        formats, value, onChange, kinds,
    } = props;
    const format = formats.find(({ name }) => name === value);
    const shownKinds = (Object.keys(KIND_TITLES) as Kind[]).filter((kind) => !kinds || kinds[kind]);

    return (
        <>
            <Select
                showSearch
                className='cvat-dataset-manager-export-format'
                placeholder='Select a format'
                value={value}
                onChange={onChange}
                options={formats.map(({ name, enabled, package: packageName }) => ({
                    value: name,
                    label: enabled ? name : `${name} (needs the Python package ${packageName})`,
                    disabled: !enabled,
                }))}
            />
            {format && (
                <div className='cvat-dataset-manager-compatibility'>
                    {shownKinds.map((kind) => <KindTag key={kind} kind={kind} format={format} />)}
                    {format.notes.map((note) => <Text key={note} type='secondary'>{note}</Text>)}
                </div>
            )}
        </>
    );
}

export default React.memo(FormatSelect);
