import { focusMain, focusPage } from './pageFocus'

const settle = () => new Promise(resolve => setTimeout(resolve, 80))

afterEach(() => { document.body.innerHTML = ''; delete navigator.userActivation })

test('the heading of the new screen takes the focus once the screen is there', async () => {
  document.body.innerHTML = '<main data-page="hero"><h1>Home</h1></main>'
  const stop = focusPage('form')
  await settle()
  expect(document.activeElement).toBe(document.body) // the previous screen is still fading out
  document.body.innerHTML = '<main data-page="form"><h1>Skills</h1></main>'
  await settle()
  expect(document.activeElement.textContent).toBe('Skills')
  stop()
})

test('a focus the screen has set itself stays, and an address just opened is left alone', async () => {
  document.body.innerHTML = '<main><h1>Account</h1><input></main>'
  document.querySelector('input').focus()
  focusPage('account')
  await settle()
  expect(document.activeElement.tagName).toBe('INPUT')
  document.activeElement.blur()
  Object.defineProperty(navigator, 'userActivation', { value: { hasBeenActive: false }, configurable: true })
  focusPage('account')
  await settle()
  expect(document.activeElement).toBe(document.body)
})

test('a person who went on with Tab while the screen was loading is not pulled back', async () => {
  document.body.innerHTML = '<nav><a href="/">Home</a><button>Theme</button></nav>'
  document.querySelector('a').focus()
  focusPage('market')
  document.querySelector('button').focus()
  document.body.insertAdjacentHTML('beforeend', '<main><h1>Market</h1></main>')
  await settle()
  expect(document.activeElement.textContent).toBe('Theme')
})

test('the skip link goes to the main content', () => {
  document.body.innerHTML = '<nav><a href="/">Home</a></nav><main><h1>Market</h1></main>'
  focusMain()
  expect(document.activeElement.tagName).toBe('MAIN')
})
