import { ShieldAlert } from 'lucide-react-native';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import { useAppStore } from '@/state';

import { StatusChip } from './StatusChip';

/** Demo, Live or Practice, shown under every screen header. */
export function ModeIndicator() {
  const { connectionMode, automationStatus } = useAppStore();
  const live = !automationStatus.dry_run && automationStatus.real_actions_allowed;

  let chip = <StatusChip label="Practice" />;
  if (connectionMode === 'demo') chip = <StatusChip tone="attention" label="Demo: sample data" />;
  else if (automationStatus.state === 'Status unavailable') {
    chip = <StatusChip tone="attention" label="Server mode unknown" />;
  } else if (live) chip = <StatusChip tone="danger" icon={ShieldAlert} label="Live sends on" />;

  return <View style={styles.row}>{chip}</View>;
}

const styles = StyleSheet.create({ row: { flexDirection: 'row' } });
