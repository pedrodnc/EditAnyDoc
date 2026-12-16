import { useEffect, useId, useState } from 'react'
import type { ButtonHTMLAttributes } from 'react'
import { createPortal } from 'react-dom'

export function HintButton({ hint, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { hint: string }) {
  const id = useId()
  const [hover, setHover] = useState(false)
  const [focus, setFocus] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  const visible = (hover || focus) && !dismissed

  useEffect(() => {
    if (!visible) return
    function dismiss(event: KeyboardEvent) {
      if (event.key !== 'Escape' || document.querySelector('dialog[open]')) return
      event.preventDefault()
      event.stopPropagation()
      setDismissed(true)
    }
    window.addEventListener('keydown', dismiss, true)
    return () => window.removeEventListener('keydown', dismiss, true)
  }, [visible])

  return <button {...props} aria-describedby={id}
    onMouseEnter={() => { setHover(true); setDismissed(false) }} onMouseLeave={() => setHover(false)}
    onFocus={event => { setFocus(event.currentTarget.matches(':focus-visible')); setDismissed(false) }}
    onBlur={() => setFocus(false)}>{children}
    {createPortal(<span id={id} role="tooltip" className="control-hint" hidden={!visible}>{hint}</span>, document.body)}
  </button>
}
