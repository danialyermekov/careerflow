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
  const blocked = jest.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
  await expect(loadChunk(broken)).rejects.toThrow('ChunkLoadError')
  blocked.mockRestore()
})
