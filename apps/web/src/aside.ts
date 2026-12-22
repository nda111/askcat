// How much of the conversation's right the panel covers (app.css's --aside), told to the few that go by it, each by itself: the conversation's column, its bar and its marks. Not by a rule
// or a variable handed down: either has the browser go over every element of a long chat again (500 messages: two frames of 60 ms and more).
let aside = 0
export function applyAside() {
  for (const e of document.querySelectorAll<HTMLElement>('.chat-scroll > [data-scroll-thumb], .chat-marks, .chat-column')) e.style.setProperty('--aside', `${aside}px`)
}
export function setAside(to: number) { aside = to; applyAside() }
