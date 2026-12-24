import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { setCountryInAddress } from '../data/marketText'
import Footer from './Footer'
import MarketChart from './MarketChart'

let container, root
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); window.history.replaceState({}, '', '/') })
const render = async node => act(async () => root.render(<AppProvider initialLanguage="en">{node}</AppProvider>))
const hrefs = () => [...container.querySelectorAll('a')].map(node => node.getAttribute('href'))

test('the footer leads to the market of the page around it', async () => {
  window.history.replaceState({}, '', '/salaries?country=ru')
  await render(<Footer />)
  expect(hrefs()).toEqual(expect.arrayContaining(['/market?country=ru', '/cities?country=ru', '/learn']))
  await act(async () => setCountryInAddress('KZ'))
  expect(hrefs()).toContain('/market')
  expect(hrefs()).not.toContain('/market?country=ru')
})

test('numbers that did not come are not "no history yet"', async () => {
  const retry = vi.fn()
  await render(<MarketChart series={undefined} title="Open" failed={retry} />)
  expect(container.querySelector('[role="alert"]')).not.toBeNull()
  expect(container.textContent).not.toContain('appears after')
  await act(async () => container.querySelector('button').click())
  expect(retry).toHaveBeenCalled()
})
