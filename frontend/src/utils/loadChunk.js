const RELOADED = 'careerflow-chunk-reload'
const ONCE_PER = 60 * 1000

// A part of the site loaded on demand. After a new release the old parts are gone from the server, and a tab opened
// before it cannot load them: reload the page to get the new version. A failure right after that is a real one. The
// time decides, not the next part that loads: with one part broken and another fine, that would reload forever.
export async function loadChunk(load) {
  try {
    return await load()
  } catch (error) {
    let reload = false
    try {
      reload = !(Date.now() - Number(sessionStorage.getItem(RELOADED)) < ONCE_PER)
      if (reload) sessionStorage.setItem(RELOADED, String(Date.now()))
    } catch { /* without storage there is nothing to stop a loop with */ reload = false }
    if (!reload) throw error
    window.location.reload()
    return new Promise(() => {})
  }
}
