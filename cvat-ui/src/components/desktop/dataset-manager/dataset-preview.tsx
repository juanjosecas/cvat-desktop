// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Text from 'antd/lib/typography/Text';

import { PreviewImage } from './interchange';

const HUE_STEP = 137.5; // degrees, makes neighbouring hues different

function getColor(labels: string[], label: string): string {
    return `hsl(${(labels.indexOf(label) * HUE_STEP) % 360}, 90%, 45%)`;
}

function toPath(ring: [number, number][], closed: boolean): string {
    return `M${ring.map((point) => point.join(',')).join('L')}${closed ? 'Z' : ''}`;
}

function PreviewCard({ image, labels }: Readonly<{ image: PreviewImage; labels: string[] }>): JSX.Element {
    const tags = image.shapes.filter(({ type }) => type === 'tag').map(({ label }) => label);
    return (
        <figure>
            <svg viewBox={`0 0 ${image.width} ${image.height}`}>
                {image.thumbnail && <image href={image.thumbnail} width={image.width} height={image.height} />}
                {image.shapes.map((shape, index) => {
                    const color = getColor(labels, shape.label);
                    const key = `${index}-${shape.label}`;
                    if (['points', 'skeleton'].includes(shape.type)) {
                        return shape.rings.flat().map(([x, y], pointIndex) => (
                            <circle key={`${key}-${pointIndex}`} cx={x} cy={y} r={image.width / 100} fill={color} />
                        ));
                    }
                    const closed = shape.type !== 'polyline';
                    return (
                        <path
                            key={key}
                            d={shape.rings.map((ring) => toPath(ring, closed)).join('')}
                            stroke={color}
                            fill={closed ? color : 'none'}
                        >
                            <title>{shape.label}</title>
                        </path>
                    );
                })}
            </svg>
            <figcaption>
                <Text ellipsis={{ tooltip: image.name }}>{image.name}</Text>
                <Text type='secondary'>{[image.subset, ...tags].join(', ')}</Text>
            </figcaption>
        </figure>
    );
}

/** The first annotated images with the outlines of the objects */
function DatasetPreview({ images, labels }: Readonly<{ images: PreviewImage[]; labels: string[] }>): JSX.Element {
    return (
        <div className='cvat-dataset-manager-preview'>
            {images.map((image) => (
                <PreviewCard key={`${image.subset}/${image.name}`} image={image} labels={labels} />
            ))}
        </div>
    );
}

export default React.memo(DatasetPreview);
