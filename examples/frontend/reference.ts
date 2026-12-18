export const trailStatus = (open: boolean): string => {
  if (!open) return 'resting'
  const state = 'ready'
  return state
}
