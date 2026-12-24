import { printDocument } from './printDocument'

afterEach(() => { jest.restoreAllMocks(); document.querySelectorAll('iframe').forEach(node => node.remove()) })

test('a blocked pop-up does not stop the export: the page prints from a hidden frame', () => {
  jest.spyOn(window, 'open').mockReturnValue(null)
  expect(() => printDocument('<html><body>Report</body></html>')).not.toThrow()
  expect(document.querySelectorAll('iframe')).toHaveLength(1)
})
