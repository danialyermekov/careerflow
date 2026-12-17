import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import Form, { completeSkill } from './Form'

jest.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.setItem('lang', 'en')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); jest.resetAllMocks() })

const render = async () => act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={jest.fn()} /></AppProvider>))
const chips = () => [...container.querySelectorAll('span')].filter(node => node.querySelector('button[aria-label]')).map(node => node.textContent.trim())
const type = async value => {
  const input = container.querySelector('input[role="combobox"]')
  await act(async () => Simulate.change(input, { target: { value } }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
}

test('Enter completes a half-typed skill and keeps a skill outside the list as typed', async () => {
  await render()
  await type('Statist')
  await type('Haskell')
  expect(chips()).toEqual(['Statistics', 'Haskell'])
})

test('suggestions cover the skills vacancies ask for', () => {
  expect(completeSkill('figm', ['Figma'])).toBe('Figma')
  expect(completeSkill('Go', ['Go', 'Google Analytics'])).toBe('Go')
})

test('choosing a target profession offers the skills its vacancies ask for most', async () => {
  api.getMarket.mockResolvedValue({ series: [], skills: [{ skill: 'sql', share: .6 }, { skill: 'powerbi', share: .4 }] })
  await render()
  const select = container.querySelector('#target-profession')
  await act(async () => Simulate.change(select, { target: { value: 'Data Analyst' } }))
  expect(api.getMarket).toHaveBeenCalledWith('Data Analyst', 30, { place: '', level: '' })
  const text = translations.en.form.target
  const addAll = [...container.querySelectorAll('button')].find(button => button.textContent === text.addAll)
  expect(container.textContent).toContain('+ SQL')
  await act(async () => addAll.click())
  expect(chips()).toEqual(['SQL', 'Power BI'])
})
