import React from 'react';
import type { StyleProp, ViewStyle } from 'react-native';
import Svg, { Polygon, Rect } from 'react-native-svg';

const LEFT_WING = '499,267 256,510 256,767 366,657 366,532 499,399';
const RIGHT_WING = '525,267 768,510 768,767 658,657 658,532 525,399';
const INNER_CHEVRON = '512,424 392,544 392,648 404,660 512,552 620,660 632,648 632,544';

export interface NextRoleMarkProps {
  size?: number;
  /** 'tile' renders the Deep Forest rounded square behind the mark; 'bare' renders transparent foreground only. */
  variant?: 'tile' | 'bare';
  backgroundColor?: string;
  markColor?: string;
  innerColor?: string;
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
}

/** Crisp vector NextRole split-portal chevron mark matching assets/icon.png. */
export function NextRoleMark({
  size = 56,
  variant = 'tile',
  backgroundColor = '#164A37',
  markColor = '#F8F5EE',
  innerColor = '#A9C9BA',
  accessibilityLabel = 'NextRole',
  style,
}: NextRoleMarkProps) {
  return (
    <Svg
      width={size}
      height={size}
      viewBox={variant === 'bare' ? '230 245 564 544' : '0 0 1024 1024'}
      accessibilityRole="image"
      accessibilityLabel={accessibilityLabel}
      style={style}
    >
      {variant === 'tile' ? (
        <Rect x={0} y={0} width={1024} height={1024} rx={224} ry={224} fill={backgroundColor} />
      ) : null}
      <Polygon points={LEFT_WING} fill={markColor} />
      <Polygon points={RIGHT_WING} fill={markColor} />
      <Polygon points={INNER_CHEVRON} fill={innerColor} />
    </Svg>
  );
}
