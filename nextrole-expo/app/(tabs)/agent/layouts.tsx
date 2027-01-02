import { ChevronDown, ChevronUp } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow, ThemedText } from '@/components';
import { useStoreSelector } from '@/state';
import { formatRelativeTime } from '@/utils';

import { Card, Notice, Screen } from './_layout';

export default function LayoutsScreen() {
  const formLayouts = useStoreSelector((s) => s.formLayouts);
  const [open, setOpen] = useState<string | null>(null);

  return (
    <Screen title="Form layouts" subtitle="How known application forms are shaped" emptyTitle="No layouts saved yet">
      <Notice text="Layouts store structure only. No names, answers or other personal data." />
      {formLayouts.map((layoutItem) => {
        const expanded = open === layoutItem.id;
        return (
          <Card key={layoutItem.id}>
            <ThemedText variant="title">{layoutItem.ats}</ThemedText>
            <ThemedText variant="caption" tone="secondary" tnum>
              {`${layoutItem.host}  ${layoutItem.field_count} fields  ${layoutItem.steps} ${layoutItem.steps === 1 ? 'step' : 'steps'}`}
            </ThemedText>
            <ActionButton
              label={expanded ? 'Hide recipe' : 'Show recipe'}
              variant="secondary"
              icon={expanded ? ChevronUp : ChevronDown}
              accessibilityState={{ expanded }}
              onPress={() => setOpen(expanded ? null : layoutItem.id)}
            />
            {expanded ? (
              <>
                <HairlineGroup>
                  <HairlineRow title="Last verified" value={formatRelativeTime(layoutItem.last_verified_at)} tnum />
                  <HairlineRow title="Notes" subtitle={layoutItem.notes} />
                </HairlineGroup>
                <HairlineGroup title="Recipe">
                  <HairlineRow title="Resume slot" subtitle={layoutItem.resume_slot} />
                  <HairlineRow title="Fields" subtitle={layoutItem.structure_fields.join(', ')} />
                </HairlineGroup>
              </>
            ) : null}
          </Card>
        );
      })}
    </Screen>
  );
}
