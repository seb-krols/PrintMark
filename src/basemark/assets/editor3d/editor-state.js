export function exportIntent(working) {
  return Object.fromEntries(
    Object.entries(working).map(([id, { action, stamp }]) => [
      id,
      { action, stamp },
    ]),
  );
}
