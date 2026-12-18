import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import About from './About'

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove() })

test.each(['en', 'ru', 'kk'])('explains how the market is counted in %s', async lang => {
  const text = translations[lang].product
  await act(async () => root.render(<AppProvider initialLanguage={lang}><About onExploreAdvisor={() => {}} /></AppProvider>))
  const section = container.querySelector('#methodology')
  expect(section.querySelector('h2').textContent).toBe(text.methodTitle)
  expect([...section.querySelectorAll('li')].map(item => item.textContent)).toEqual(text.methodItems)
  expect(text.methodItems).toHaveLength(6)
})
