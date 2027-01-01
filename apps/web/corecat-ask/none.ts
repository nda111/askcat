// 'askcat:ask-view' on a corecat without views (before 1.12.0: the published site's 1.8.0): nothing drawn, a card's text as before
export const AskView = null
export const canDraw = (_: unknown) => false
export const viewDefaults = () => ({})
export const answerSays = () => 'once' as const
export const viewMissing = () => [] as string[]
