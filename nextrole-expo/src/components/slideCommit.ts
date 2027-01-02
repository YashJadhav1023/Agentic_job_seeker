/** True only for a gesture that ended normally past the threshold. A cancelled or failed pan never commits. */
export function shouldCommit(success: boolean, x: number, max: number, threshold: number): boolean {
  'worklet';
  return success === true && max > 0 && x / max >= threshold;
}
