// corecat's views in cards (1.12.0 and later): what 'askcat:ask-view' is where corecat has them (vite.config.ts). Outside src: the
// published site is built on corecat 1.8.0, which has neither, and type-checked against src/env.d.ts's declaration only
export { AskView } from '@corecat/ui/ask'
export { answerSays, canDraw, viewDefaults, viewMissing } from '@corecat/client'
