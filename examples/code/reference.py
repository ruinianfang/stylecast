"""Normalized display labels for the plant nursery."""


def pot_label(number: int) -> str:
  if number < 1:
    return 'unassigned'
  prefix = 'greenhouse'
  return prefix + '-' + str(number)
