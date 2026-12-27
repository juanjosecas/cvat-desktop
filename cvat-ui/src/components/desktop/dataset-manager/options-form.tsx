// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Checkbox from 'antd/lib/checkbox';
import Collapse from 'antd/lib/collapse';
import InputNumber from 'antd/lib/input-number';
import Select from 'antd/lib/select';
import Text from 'antd/lib/typography/Text';

import ClassMapping from './class-mapping';
import {
    DatasetSummary, Kind, KIND_TITLES, PipelineOptions,
} from './interchange';

const SPLIT_SUBSETS = ['train', 'val', 'test'];
const DEFAULT_SPLIT = { train: 80, val: 10, test: 10 };

interface Props {
    /** The contents of the dataset before applying the options */
    summary: DatasetSummary | null;
    value: PipelineOptions;
    onChange: (options: PipelineOptions) => void;
    /** Show the options that only make sense for writing files */
    exporting: boolean;
}

function OptionsForm(props: Readonly<Props>): JSX.Element {
    const {
        summary, value, onChange, exporting,
    } = props;
    const update = (changes: PipelineOptions): void => onChange({ ...value, ...changes });
    const split = value.split ?? {};
    const isSplit = Object.keys(split).length > 0;

    const filters = (
        <div className='cvat-dataset-manager-options'>
            <Text>Subsets</Text>
            <Select
                mode='multiple'
                placeholder='All'
                value={value.subsets ?? []}
                options={Object.keys(summary?.subsets ?? {}).map((name) => ({ value: name, label: name }))}
                onChange={(subsets: string[]) => update({ subsets: subsets.length ? subsets : undefined })}
            />
            <Text>Annotation types</Text>
            <Select
                mode='multiple'
                placeholder='All'
                value={value.kinds ?? []}
                options={(Object.keys(summary?.kinds ?? KIND_TITLES) as Kind[])
                    .map((kind) => ({ value: kind, label: KIND_TITLES[kind] }))}
                onChange={(kinds: Kind[]) => update({ kinds: kinds.length ? kinds : undefined })}
            />
            <Text>Image names</Text>
            <Select
                mode='tags'
                open={false}
                placeholder='All, or patterns like folder/*.png'
                value={value.images ?? []}
                onChange={(images: string[]) => update({ images })}
            />
            <Text>Frames</Text>
            <span className='cvat-dataset-manager-frames'>
                <InputNumber
                    min={0}
                    placeholder='First'
                    value={value.first_frame}
                    onChange={(frame) => update({ first_frame: frame ?? undefined })}
                />
                <InputNumber
                    min={value.first_frame ?? 0}
                    placeholder='Last'
                    value={value.last_frame}
                    onChange={(frame) => update({ last_frame: frame ?? undefined })}
                />
            </span>
            <Checkbox
                checked={value.skip_unannotated}
                onChange={({ target }) => update({ skip_unannotated: target.checked })}
            >
                Skip images without annotations
            </Checkbox>
        </div>
    );

    const splitting = (
        <div className='cvat-dataset-manager-options'>
            <Checkbox
                checked={isSplit}
                onChange={({ target }) => update({ split: target.checked ? DEFAULT_SPLIT : undefined })}
            >
                Split images randomly into new subsets
            </Checkbox>
            {isSplit && (
                <>
                    {SPLIT_SUBSETS.map((name) => (
                        <React.Fragment key={name}>
                            <Text>{name}</Text>
                            <InputNumber
                                min={0}
                                max={100}
                                addonAfter='%'
                                value={split[name]}
                                onChange={(ratio) => update({ split: { ...split, [name]: ratio ?? 0 } })}
                            />
                        </React.Fragment>
                    ))}
                    <Text>Random seed</Text>
                    <InputNumber
                        precision={0}
                        value={value.seed ?? 0}
                        onChange={(seed) => update({ seed: seed ?? 0 })}
                    />
                </>
            )}
        </div>
    );

    const geometry = (
        <div className='cvat-dataset-manager-options'>
            <Text>{exporting ? 'Coordinates to write' : 'Coordinates in the file'}</Text>
            <Select
                value={Boolean(value.pixel_centers)}
                options={[
                    { value: false, label: 'The origin is the corner of the first pixel (default)' },
                    { value: true, label: 'The origin is the center of the first pixel' },
                ]}
                onChange={(pixelCenters: boolean) => update({ pixel_centers: pixelCenters })}
            />
            {exporting && (
                <Checkbox
                    checked={value.convert_shapes}
                    onChange={({ target }) => update({ convert_shapes: target.checked })}
                >
                    Convert the shapes that the format does not support, for example masks to boxes
                </Checkbox>
            )}
        </div>
    );

    return (
        <Collapse
            size='small'
            defaultActiveKey={['classes']}
            items={[
                ...(summary ? [{
                    key: 'classes',
                    label: 'Classes',
                    children: (
                        <ClassMapping
                            labels={summary.labels}
                            value={value.label_mapping ?? {}}
                            onChange={(mapping) => update({ label_mapping: mapping })}
                        />
                    ),
                }] : []),
                { key: 'filters', label: 'Select a part of the dataset', children: filters },
                { key: 'geometry', label: 'Coordinates and shapes', children: geometry },
                { key: 'split', label: 'Subsets', children: splitting },
            ]}
        />
    );
}

export default React.memo(OptionsForm);
