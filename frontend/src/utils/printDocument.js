// Opens the print dialog (where a report is saved as PDF) for a complete HTML document: in a window of its own, or,
// when the browser blocks it, in a hidden frame of this page.
export function printDocument(html) {
  const fill = target => {
    target.document.write(html)
    target.document.close()
    target.onload = async () => { await target.document.fonts?.ready; target.focus(); target.print() }
  }
  const win = window.open('', '_blank', 'width=800,height=900')
  if (win && !win.closed) {
    fill(win)
    return
  }
  document.getElementById('print-frame')?.remove()
  const frame = document.createElement('iframe')
  frame.id = 'print-frame'
  frame.title = 'PDF'
  frame.setAttribute('aria-hidden', 'true')
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0'
  document.body.appendChild(frame)
  fill(frame.contentWindow)
}
