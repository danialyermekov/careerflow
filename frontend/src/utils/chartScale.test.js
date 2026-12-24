import { axisTicks, shareLimit, spreadLabels } from './chartScale'

test.each([[4090, 4639], [219, 4639], [9, 241], [0, 1], [5, 5], [0, 0], [99, 101], [3, 10], [199999, 1200000], [0, 14402]])(
  'marks are round, evenly spaced and cover %i to %i', (low, high) => {
    for (const zero of [false, true]) {
      const ticks = axisTicks(low, high, { zero })
      expect(ticks[0]).toBeLessThanOrEqual(low)
      expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(high)
      expect(ticks.length).toBeGreaterThanOrEqual(2)
      expect(ticks.length).toBeLessThanOrEqual(6)
      expect(ticks.every(Number.isInteger)).toBe(true)
      expect(new Set(ticks.slice(1).map((tick, index) => tick - ticks[index])).size).toBe(1)
      if (zero) expect(ticks[0]).toBe(0)
    }
  })

test('shares share one round limit', () => {
  expect([[0.09, 0.02], [0.1], [0.28], [0.82], [], [1]].map(shareLimit)).toEqual([0.1, 0.1, 0.3, 1, 0.1, 1])
})

test('labels that would overlap move apart and stay inside', () => {
  expect(spreadLabels([50, 10, 52], 10, 0, 100)).toEqual([50, 10, 60])
  expect(spreadLabels([99, 98, 97], 10, 0, 100)).toEqual([100, 90, 80])
})
