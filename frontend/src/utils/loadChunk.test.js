import { loadChunk } from './loadChunk'

const KEY = 'careerflow-chunk-reload'
const broken = async () => { throw new Error('ChunkLoadError') }
beforeEach(() => sessionStorage.clear())

test('another part that loads fine does not allow a second reload', async () => {
  const reloadedAt = String(Date.now())
  sessionStorage.setItem(KEY, reloadedAt)
  await expect(loadChunk(async () => 'part')).resolves.toBe('part')
  expect(sessionStorage.getItem(KEY)).toBe(reloadedAt)
  await expect(loadChunk(broken)).rejects.toThrow('ChunkLoadError')
})

test('without storage a failure is an error at once: nothing would stop the reloads', async () => {
  const blocked = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
  await expect(loadChunk(broken)).rejects.toThrow('ChunkLoadError')
  blocked.mockRestore()
})

test('a download stopped by leaving the page does not bring the visitor back', async () => {
  vi.useFakeTimers()
  try {
    const settled = vi.fn()
    loadChunk(async () => { window.dispatchEvent(new Event('beforeunload')); throw new Error('aborted') }).then(settled, settled)
    await vi.advanceTimersByTimeAsync(9000)
    expect(settled).not.toHaveBeenCalled()
    expect(sessionStorage.getItem(KEY)).toBeNull() // no reload asked for
    await vi.advanceTimersByTimeAsync(2000)
    expect(sessionStorage.getItem(KEY)).not.toBeNull() // the visitor stayed: now it is a failure like any other
  } finally { vi.useRealTimers() }
})
