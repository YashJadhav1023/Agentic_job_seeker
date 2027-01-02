import type { Href } from 'expo-router';

// Single cast point: Stage 3C/3D routes do not exist yet, so typedRoutes cannot know them.
export function asHref(path: string): Href {
  return path as Href;
}

export function runDetailHref(runId: string): Href {
  return asHref(`/(tabs)/home/runs/${encodeURIComponent(runId)}`);
}
