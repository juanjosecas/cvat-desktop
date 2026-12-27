// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useEffect, useState } from 'react';
import { useLocation } from 'react-router';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Card from 'antd/lib/card';
import Checkbox from 'antd/lib/checkbox';
import Radio from 'antd/lib/radio';

import FormatSelect from './format-select';
import InstanceSelect, { InstanceRef } from './instance-select';
import {
    DatasetSummary, FormatInfo, Inspection, OperationReport, PipelineOptions,
} from './interchange';
import OptionsForm from './options-form';
import PathInput from './path-input';
import { IssueList, OperationStatus, SummaryText } from './reports';
import SourceSection from './source-section';
import { useOperation } from './use-operation';

/** Keeps everything, so the report describes the complete project */
const SUMMARY_FORMAT = 'Datumaro 1.0';
const CHECK_DELAY = 500; // ms

interface Props {
    formats: FormatInfo[];
    /** Read the dataset from files instead of a project */
    converting: boolean;
}

/** Exports a project or a task, or converts dataset files */
function ExportForm({ formats, converting }: Readonly<Props>): JSX.Element {
    const projectId = Number(new URLSearchParams(useLocation().search).get('project'));
    const inspection = useOperation<Inspection>('inspect');
    const overview = useOperation<OperationReport>('export');
    const check = useOperation<OperationReport>(converting ? 'convert' : 'export');
    const operation = useOperation<OperationReport>(converting ? 'convert' : 'export');
    const [source, setSource] = useState('');
    const [instance, setInstance] = useState<InstanceRef | null>(
        projectId ? { type: 'project', id: projectId } : null,
    );
    const [instanceType, setInstanceType] = useState<InstanceRef['type']>('project');
    const [format, setFormat] = useState<string | null>(null);
    const [target, setTarget] = useState('');
    const [saveMedia, setSaveMedia] = useState(true);
    const [compress, setCompress] = useState(true);
    const [strict, setStrict] = useState(false);
    const [options, setOptions] = useState<PipelineOptions>({});

    const summary: DatasetSummary | null = (
        converting ? inspection.result?.summary : overview.result?.summary
    ) ?? null;
    const sourceParams = converting ?
        { source, source_format: inspection.result?.format } :
        { [`${instance?.type}_id`]: instance?.id };

    useEffect(() => {
        if (instance) {
            overview.run({ [`${instance.type}_id`]: instance.id, format: SUMMARY_FORMAT });
        }
    }, [instance]);

    // Losses are reported before the export, for the current options
    useEffect(() => {
        operation.reset();
        check.reset();
        if (!format || !summary) {
            return () => {};
        }
        const timeout = setTimeout(() => check.run({
            ...sourceParams,
            format,
            options,
            ...(converting ? { target: '/', dry_run: true } : {}),
        }), CHECK_DELAY);
        return () => clearTimeout(timeout);
    }, [format, options, summary]);

    const { result } = operation;

    return (
        <>
            {converting ? (
                <SourceSection
                    formats={formats}
                    source={source}
                    inspection={inspection}
                    onChangeSource={(path) => {
                        setSource(path);
                        setOptions({});
                        inspection.reset();
                    }}
                />
            ) : (
                <Card size='small' title='Source'>
                    <Radio.Group
                        value={instanceType}
                        onChange={(event) => {
                            setInstanceType(event.target.value);
                            setInstance(null);
                            setOptions({});
                            overview.reset();
                        }}
                    >
                        <Radio.Button value='project'>Project</Radio.Button>
                        <Radio.Button value='task'>Task</Radio.Button>
                    </Radio.Group>
                    <InstanceSelect
                        key={instanceType}
                        type={instanceType}
                        value={instance?.id ?? null}
                        onChange={(id) => {
                            setInstance({ type: instanceType, id });
                            setOptions({});
                        }}
                    />
                    <OperationStatus
                        progress={overview.progress}
                        error={overview.error}
                        onCancel={overview.cancel}
                    />
                    {summary && <SummaryText summary={summary} />}
                </Card>
            )}
            {summary && (
                <>
                    <Card size='small' title='Format'>
                        <FormatSelect
                            formats={formats}
                            value={format}
                            kinds={summary.kinds}
                            onChange={setFormat}
                        />
                        <OperationStatus
                            progress={check.progress}
                            error={check.error}
                            onCancel={check.cancel}
                        />
                        {check.result && <IssueList issues={check.result.issues} />}
                    </Card>
                    <OptionsForm exporting summary={summary} value={options} onChange={setOptions} />
                    <Card size='small' title='Save to'>
                        <Radio.Group
                            value={compress}
                            onChange={(event) => {
                                setCompress(event.target.value);
                                setTarget('');
                            }}
                        >
                            <Radio.Button value>ZIP archive</Radio.Button>
                            <Radio.Button value={false}>Empty folder</Radio.Button>
                        </Radio.Group>
                        <PathInput
                            value={target}
                            kinds={[compress ? 'save' : 'directory']}
                            placeholder={compress ? 'Path of the new archive' : 'Path of an empty or a new folder'}
                            defaultName={`${format ?? 'dataset'}.zip`}
                            onChange={setTarget}
                        />
                        {target && compress !== target.toLowerCase().endsWith('.zip') && (
                            <Alert
                                type='warning'
                                showIcon
                                message={compress ? 'The name has to end with .zip' : 'The name cannot end with .zip'}
                            />
                        )}
                        <Checkbox checked={saveMedia} onChange={(event) => setSaveMedia(event.target.checked)}>
                            Include images
                        </Checkbox>
                        <Checkbox checked={strict} onChange={(event) => setStrict(event.target.checked)}>
                            Do not write files if anything would be lost
                        </Checkbox>
                    </Card>
                    <div className='cvat-dataset-manager-start'>
                        <Button
                            type='primary'
                            disabled={
                                !!operation.progress || !format || !target ||
                                compress !== target.toLowerCase().endsWith('.zip')
                            }
                            onClick={() => operation.run({
                                ...sourceParams, target, format, options, save_media: saveMedia, strict,
                            })}
                        >
                            {converting ? 'Convert' : 'Export'}
                        </Button>
                    </div>
                </>
            )}
            <OperationStatus
                progress={operation.progress}
                error={operation.error}
                onCancel={operation.cancel}
            />
            {result && (
                <Alert
                    type='success'
                    showIcon
                    className='cvat-dataset-manager-result'
                    message={`Saved to ${result.target}`}
                    description={<SummaryText summary={result.summary} />}
                />
            )}
        </>
    );
}

export default React.memo(ExportForm);
