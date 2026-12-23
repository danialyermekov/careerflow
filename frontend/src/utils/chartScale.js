const STEPS = [1, 2, 2.5, 5, 10]

// Round axis marks that cover the values: [4000, 4250, 4500, 4750] for 4,090 to 4,639. The first and the last mark are the
// edges of the plot, so a value is always drawn where its number stands on the axis.
export function axisTicks(low, high, { zero = false, count = 4 } = {}) {
  const bottom = zero ? 0 : Math.max(0, low)
  const range = Math.max(high - bottom, 1)
  const magnitude = 10 ** Math.floor(Math.log10(range / count))
  const step = Math.max(1, STEPS.map(size => size * magnitude).find(size => range / size <= count && Number.isInteger(size)) || 10 * magnitude)
  const first = Math.floor(bottom / step) * step
  const ticks = [first]
  while (ticks[ticks.length - 1] < high || ticks.length < 2) ticks.push(ticks[ticks.length - 1] + step)
  return ticks
}

const SHARE_LIMITS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1]

// The scale of a column of shares or of a chart of them: from zero to a round number just above the largest.
export function shareLimit(shares) {
  const largest = Math.max(0, ...shares)
  return SHARE_LIMITS.find(limit => largest <= limit) || 1
}

// Labels at the ends of lines keep at least `gap` between them, in order, inside [low, high].
export function spreadLabels(positions, gap, low, high) {
  const order = positions.map((position, index) => ({ position, index })).sort((a, b) => a.position - b.position)
  order.forEach((item, rank) => { item.position = Math.max(item.position, rank ? order[rank - 1].position + gap : low) })
  for (let rank = order.length - 1; rank >= 0; rank -= 1) {
    order[rank].position = Math.min(order[rank].position, rank === order.length - 1 ? high : order[rank + 1].position - gap)
  }
  const result = []
  order.forEach(({ position, index }) => { result[index] = position })
  return result
}
