import { BETA_PATH, BETA_VIEW } from './betaMark'
// askcat's logo (public/icons/logo.svg: for now, a cat-headed speech bubble), in the colour of the text around it
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <path d="M4 10 L4 3.5 L8.5 7 L15.5 7 L20 3.5 L20 10 C21.3 11 22 12.4 22 14 C22 17 19.6 19 16.5 19 L10.5 19 L5.5 22.5 L6.4 18.7 C3.9 18.1 2 16.3 2 14 C2 12.4 2.7 11 4 10 Z M6.8 13.6 A1.25 1.25 0 1 0 9.3 13.6 A1.25 1.25 0 1 0 6.8 13.6 Z M10.75 13.6 A1.25 1.25 0 1 0 13.25 13.6 A1.25 1.25 0 1 0 10.75 13.6 Z M14.7 13.6 A1.25 1.25 0 1 0 17.2 13.6 A1.25 1.25 0 1 0 14.7 13.6 Z" fillRule="evenodd" fill="currentColor" />
    </svg>
  )
}

/** askcat's wordmark: its name, with a small handwritten "Beta" at its top right (betaMark.ts: Caveat's outlines, drawn once by
 *  tools/beta_mark.py). The mark lies over the corner, out of the layout: the name is as wide, as tall and on the same line as without it.
 *  Read out as "askcat Beta" (the same word in every language) */
export function Wordmark({ name = 'askcat' }: { name?: string }) {
  return (
    <span className="relative" data-wordmark="">
      {name}
      <svg viewBox={BETA_VIEW} className="askcat-beta" aria-hidden="true" data-beta=""><path d={BETA_PATH} fill="currentColor" /></svg>
      <span className="sr-only"> Beta</span>
    </span>
  )
}
