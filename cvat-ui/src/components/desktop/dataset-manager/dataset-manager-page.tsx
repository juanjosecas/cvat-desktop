// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import '../styles.scss';
import './styles.scss';
import React, { useEffect, useState } from 'react';
import { useHistory, useParams } from 'react-router';
import notification from 'antd/lib/notification';
import Tabs from 'antd/lib/tabs';
import Title from 'antd/lib/typography/Title';

import ExportForm from './export-form';
import ImportForm from './import-form';
import { FormatInfo, getFormats } from './interchange';

function DatasetManagerPage(): JSX.Element {
    const history = useHistory();
    const { mode } = useParams<{ mode: 'import' | 'export' | 'convert' }>();
    const [formats, setFormats] = useState<FormatInfo[]>([]);

    useEffect(() => {
        getFormats().then(setFormats).catch((error) => notification.error({
            message: 'Could not get the list of formats',
            description: String(error),
        }));
    }, []);

    return (
        <div className='cvat-desktop-page cvat-dataset-manager-page'>
            <Title level={3}>Import / Export Manager</Title>
            <Tabs
                activeKey={mode}
                destroyInactiveTabPane
                onChange={(key) => history.push(`/dataset-manager/${key}`)}
                items={[
                    { key: 'import', label: 'Import', children: <ImportForm formats={formats} /> },
                    {
                        key: 'export',
                        label: 'Export',
                        children: <ExportForm formats={formats} converting={false} />,
                    },
                    {
                        key: 'convert',
                        label: 'Convert Files',
                        children: <ExportForm formats={formats} converting />,
                    },
                ]}
            />
        </div>
    );
}

export default React.memo(DatasetManagerPage);
