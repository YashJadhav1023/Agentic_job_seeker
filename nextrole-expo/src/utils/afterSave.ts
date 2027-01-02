/** Store writes answer at once in Demo mode and after the server in Live mode; run `then` with that answer. */
export function afterSave(result: boolean | Promise<boolean>, then: (saved: boolean) => void): void {
  if (typeof result === 'boolean') then(result);
  else void result.then(then);
}
