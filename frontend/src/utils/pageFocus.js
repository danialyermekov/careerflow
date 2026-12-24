// Moving between screens without loading a page leaves the keyboard and the screen reader where the removed button was:
// nowhere. The heading of the new screen takes the focus, so it is read out and Tab goes on from there.

const WAIT_MS = 5000 // for a screen whose code or data still loads

export function focusMain() {
  const main = document.querySelector('main')
  if (!main) return
  main.tabIndex = -1
  main.focus()
}

// `page` names the screen for those that fade in while the previous one fades out (data-page on their <main>).
export function focusPage(page) {
  // A freshly opened address is read from its top by the browser itself.
  if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return () => {}
  const named = page === 'hero' || page === 'form'
  const started = Date.now()
  const pressed = document.activeElement
  let timer
  const look = () => {
    const main = [...document.querySelectorAll('main')].find(item => (named ? item.dataset.page === page : !item.dataset.page))
    const heading = main?.querySelector('h1')
    if (!heading) {
      if (Date.now() - started < WAIT_MS) timer = setTimeout(look, 50)
      return
    }
    // Set by the screen itself, or the person has gone on with Tab while it was loading.
    const now = document.activeElement
    if (main.contains(now) || (now !== document.body && now !== pressed)) return
    heading.tabIndex = -1
    heading.focus({ preventScroll: true })
  }
  timer = setTimeout(look, 0)
  return () => clearTimeout(timer)
}
