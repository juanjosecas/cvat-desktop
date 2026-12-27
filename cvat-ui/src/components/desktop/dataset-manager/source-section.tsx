// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Card from 'antd/lib/card';
import Select from 'antd/lib/select';

import DatasetPreview from './dataset-preview';
import { FormatInfo, Inspection } from './interchange';
import PathInput from './path-input';
import { IssueList, OperationStatus, SummaryText } from './reports';
import { Operation } from './use-operation';

interface Props {
    formats: FormatInfo[];
    source: string;
    onChangeSource: (source: string) => void;
    inspection: Operation<Inspection>;
}

/** Selects the files to read, detects their format and shows the contents */
function SourceSection(props: Readonly<Props>): JSX.Element {
    const {
        formats, source, onChangeSource, inspection,
    } = props;
    const { result } = inspection;
    const importFormats = new Set(formats
        .filter(({ enabled }) => enabled)
        .flatMap(({ import_format: name }) => (name ? [name] : [])));

    const inspect = (path: string, format?: string): void => {
        inspection.run({ source: path, format });
    };

    return (
        <Card size='small' title='Dataset'>
            <PathInput
                value={source}
                kinds={['file', 'directory']}
                placeholder='Path of a ZIP archive, an annotation file or a folder'
                onChange={onChangeSource}
            />
            <Button disabled={!source || !!inspection.progress} onClick={() => inspect(source)}>
                Detect Format and Preview
            </Button>
            <OperationStatus
                progress={inspection.progress}
                error={inspection.error}
                onCancel={inspection.cancel}
            />
            {(result || inspection.error) && (
                <Select
                    showSearch
                    className='cvat-dataset-manager-import-format'
                    placeholder='Select the format'
                    value={result?.format}
                    options={[...importFormats].map((name) => ({
                        value: name,
                        label: result?.detected_formats.includes(name) ? `${name} (detected)` : name,
                    }))}
                    onChange={(format: string) => inspect(source, format)}
                />
            )}
            {result && !result.format && (
                <Alert type='warning' showIcon message='The format was not recognized. Select it manually.' />
            )}
            {result?.summary && (
                <>
                    <SummaryText summary={result.summary} />
                    {!!result.issues?.length && <IssueList issues={result.issues} />}
                    <DatasetPreview images={result.preview ?? []} labels={Object.keys(result.summary.labels)} />
                </>
            )}
        </Card>
    );
}

export default React.memo(SourceSection);
