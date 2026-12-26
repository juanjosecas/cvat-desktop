// Copyright (C) 2020-2022 Intel Corporation
// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import { useSelector } from 'react-redux';
import Text from 'antd/lib/typography/Text';
import { Row, Col } from 'antd/lib/grid';
import Empty from 'antd/lib/empty';

import config from 'config';
import { CombinedState } from 'reducers';

interface Props {
    notFound?: boolean;
}

export default function EmptyListComponent(props: Readonly<Props>): JSX.Element {
    const { notFound = false } = props;
    const isSingleUser = useSelector((state: CombinedState) => state.plugins.list.SINGLE_USER);

    return (
        <div className='cvat-empty-models-list'>
            <Empty
                image={notFound ? Empty.PRESENTED_IMAGE_SIMPLE : Empty.PRESENTED_IMAGE_DEFAULT}
                description={(
                    notFound ? <Text strong>No models found</Text> : (
                        <div>
                            <Row justify='center' align='middle'>
                                <Col>
                                    <Text strong>No models deployed yet...</Text>
                                </Col>
                            </Row>
                            <Row justify='center' align='middle'>
                                <Col>
                                    <Text type='secondary'>To annotate your tasks automatically</Text>
                                </Col>
                            </Row>
                            <Row justify='center' align='middle'>
                                <Col>
                                    {isSingleUser ? (
                                        <Text type='secondary'>
                                            install LibreYOLO and copy its weights to the models folder,
                                            as described in cvat-desktop/README.md
                                        </Text>
                                    ) : (
                                        <>
                                            <Text type='secondary'>deploy a model with </Text>
                                            <a href={`${config.NUCLIO_GUIDE}`}>nuclio</a>
                                        </>
                                    )}
                                </Col>
                            </Row>
                        </div>
                    )
                )}
            />
        </div>
    );
}
