/** (from package.json: see vite.config.ts) */
declare const __VERSION__: string
declare const __BUILT__: string
/** A test build (DBCAT_TEST=1): its server and hub are on this computer, over http */
declare const __TEST__: boolean

/** corecat's views in cards (1.12.0: @corecat/ui/ask's AskView, @corecat/client's helpers), or none on an older corecat (the published
 *  site's 1.8.0): vite.config.ts points it at corecat-ask/real.ts or corecat-ask/none.ts. A card whose view can't be drawn shows its text */
declare module 'askcat:ask-view' {
  import type { ComponentType, ReactNode } from 'react'
  export type ViewAnswer = Record<string, string | number | string[] | null>
  export type ViewLike = { v: number; summary?: string; blocks: { type: string; id?: string }[] }
  export const AskView: ComponentType<{ view: ViewLike; value: ViewAnswer; onChange: (next: ViewAnswer) => void; lang?: 'en' | 'ko'; disabled?: boolean; markdown?: (text: string) => ReactNode }> | null
  export function canDraw(view: unknown): view is ViewLike
  export function viewDefaults(view: ViewLike): ViewAnswer
  export function answerSays(view: ViewLike, answer: ViewAnswer): 'once' | 'no'
  export function viewMissing(view: ViewLike, answer: ViewAnswer): string[]
}
