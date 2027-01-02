import { Check, Circle, AlertTriangle } from 'lucide-react-native';
import React from 'react';

import { formatPercent } from '@/utils';

import { StatusChip } from './StatusChip';

export interface MatchBadgeProps {
  /** 0–100 */
  score: number;
}

export function MatchBadge({ score }: MatchBadgeProps) {
  const value = Math.min(100, Math.max(0, score));
  const match =
    value >= 75
      ? ({ tone: 'verified', word: 'Strong', icon: Check } as const)
      : value >= 50
        ? ({ tone: 'attention', word: 'Partial', icon: AlertTriangle } as const)
        : ({ tone: 'neutral', word: 'Low', icon: Circle } as const);

  return <StatusChip tone={match.tone} icon={match.icon} tnum label={`${formatPercent(value)} ${match.word}`} />;
}
