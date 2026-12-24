const RELOADED = 'careerflow-chunk-reload'
const ONCE_PER = 60 * 1000
const LEAVING = 10 * 1000

// Going to another page or refreshing stops the downloads of this one. That is not a failure, and a reload then would
// take the visitor back from where they are going. The next page can take seconds, and this one lives on until it answers.
let leftAt = -LEAVING
const leave = () => { leftAt = Date.now() }
if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', leave)
  window.addEventListener('pagehide', leave)
}

// A part of the site loaded on demand. After a new release the old parts are gone from the server, and a tab opened
// before it cannot load them: reload the page to get the new version. A failure right after that is a real one. The
// time decides, not the next part that loads: with one part broken and another fine, that would reload forever.
export async function loadChunk(load) {
  try {
    return await load()
  } catch (error) {
    // Still here after the wait: the visitor stayed (cancelled the move, or it was a download).
    while (Date.now() - leftAt < LEAVING) await new Promise(resolve => { setTimeout(resolve, leftAt + LEAVING - Date.now()) })
    let reload
    try {
      reload = !(Date.now() - Number(sessionStorage.getItem(RELOADED)) < ONCE_PER)
      if (reload) sessionStorage.setItem(RELOADED, String(Date.now()))
    } catch { /* without storage there is nothing to stop a loop with */ reload = false }
    if (!reload) throw error
    window.location.reload()
    return new Promise(() => {})
  }
}
