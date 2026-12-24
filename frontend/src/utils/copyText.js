export const copyText = (text) => {
  // Modern API - works only on HTTPS/localhost
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text)
  }

  // Fallback for HTTP / local network
  const el = document.createElement('textarea')
  el.value = text
  el.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0'
  document.body.appendChild(el)
  el.focus()
  el.select()
  try {
    document.execCommand('copy')
  } catch (e) {
    console.warn('Copy failed', e)
  }
  document.body.removeChild(el)
}
