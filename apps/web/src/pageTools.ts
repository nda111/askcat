// What only this page holds of askcat's settings (1.0.0-dev.46, corecat 1.13's page tools): the language, the default model for new chats and
// the text size, kept in this browser. The server's plugin says the tools (plugin.py's app.page_tool: page_settings, change_page_settings);
// the newest open askcat page of the account answers them here, through the hub (servePageTools). A change is worded here as one card,
// a box for each setting, and given back as one step (`undo`), which askcat's @app.undo hands to a page again to undo or redo.
import { PageToolError, servePageTools } from '@corecat/client'
import { chatsNow, setDefaultModel } from './chats'
import { langChoice, setLang, type LangChoice } from './i18n'
import { modelsNow } from './models'
import { setTextStep, SIZES } from './textSize'

export const PAGE_SETTINGS = ['language', 'default_model', 'text_size'] as const
type Name = (typeof PAGE_SETTINGS)[number]
const STEPS = ['smallest', 'small', 'normal', 'large', 'largest'] as const
const LANGS: LangChoice[] = ['auto', 'en', 'ko']
type Lang = 'en' | 'ko'

const WORDS = {
  en: {
    language: 'Language', default_model: 'Default model', text_size: 'Text size', head: "Change askcat's page settings in this browser",
    one: '1 setting', n: '{n} settings', undo: 'It can be undone in one step afterwards.', none: '(none)', step: "askcat's page settings: {names}",
    auto: 'As the browser', en: 'English', ko: '한국어', smallest: 'Smallest', small: 'Small', normal: 'Normal', large: 'Large', largest: 'Largest',
  },
  ko: {
    language: '언어', default_model: '기본 모델', text_size: '글자 크기', head: '이 브라우저의 askcat 페이지 설정 바꾸기',
    one: '설정 1개', n: '설정 {n}개', undo: '나중에 한 번에 되돌릴 수 있어요.', none: '(없음)', step: 'askcat 페이지 설정: {names}',
    auto: '브라우저 설정 따르기', en: 'English', ko: '한국어', smallest: '아주 작게', small: '작게', normal: '보통', large: '크게', largest: '아주 크게',
  },
} as const

function textStep(): number {
  const n = Number(localStorage.getItem('askcat:text-size'))
  return localStorage.getItem('askcat:text-size') !== null && Number.isInteger(n) && n >= 0 && n < SIZES.length ? n : 2
}

/** What each is now, as the tools give it */
export function pageSettingsNow(): Record<Name, string> {
  return { language: langChoice(), default_model: chatsNow().model || '', text_size: STEPS[textStep()] ?? 'normal' }
}

function shown(name: Name, v: string, lang: Lang): string {
  const w = WORDS[lang]
  if (name === 'default_model') return v || w.none
  return (w as Record<string, string>)[v] ?? v
}

/** The changes asked for, checked: [name, was, to] of those that change anything */
function planned(args: Record<string, unknown>): [Name, string, string][] {
  const now = pageSettingsNow(), out: [Name, string, string][] = []
  const given = PAGE_SETTINGS.filter((k) => args[k] !== undefined && args[k] !== null)
  if (!given.length) throw new PageToolError('bad-args', 'Give one or more of: language (auto, en, ko), default_model (<source>/<model>), text_size (smallest, small, normal, large, largest).')
  for (const k of given) {
    const v = args[k]
    if (typeof v !== 'string') throw new PageToolError('bad-args', `${k}: text`)
    if (k === 'language' && !LANGS.includes(v as LangChoice)) throw new PageToolError('bad-args', 'language: auto, en or ko')
    if (k === 'text_size' && !(STEPS as readonly string[]).includes(v)) throw new PageToolError('bad-args', `text_size: ${STEPS.join(', ')}`)
    if (k === 'default_model') {
      const m = modelsNow()
      if (!m.models.some((x) => x.id === v))
        throw new PageToolError('bad-args', `default_model: no model ${v} here. The models: ${m.models.slice(0, 30).map((x) => x.id).join(', ') || 'none yet'}`)
    }
    if (now[k] !== v) out.push([k, now[k], v])
  }
  return out
}

function put(name: Name, v: string) {
  if (name === 'language') setLang(v as LangChoice)
  else if (name === 'text_size') setTextStep(Math.max(0, (STEPS as readonly string[]).indexOf(v)))
  else setDefaultModel(v)
}

/** askcat's page tools answered here, from now on (the function stops it) */
export function servePageSettings(): () => void {
  return servePageTools('askcat', {
    tools: {
      page_settings: { run: () => ({ data: { ...pageSettingsNow(), language_shown: document.documentElement.lang || 'en' } }) },
      change_page_settings: {
        card: (args, lang) => {
          const changes = planned(args), w = WORDS[lang]
          if (!changes.length) throw new PageToolError('bad-args', 'Nothing to change: every one is set so already.')
          const rows = changes.map(([k, a, b]) => ({ id: k, text: `${w[k]}: ${shown(k, a, lang)} → ${shown(k, b, lang)}` }))
          const head = `${w.head} (${rows.length === 1 ? w.one : w.n.replace('{n}', String(rows.length))}):`
          return { text: `${head}\n${rows.map((r) => `- ${r.text}`).join('\n')}\n${w.undo}`, view: { v: 1, summary: w.head, blocks: [{ type: 'checks', id: 'settings', rows }] } }
        },
        run: (args, { answer }) => {
          const ticked = answer && Array.isArray(answer.settings) ? new Set(answer.settings as string[]) : null
          const changes = planned(args).filter(([k]) => !ticked || ticked.has(k))
          if (!changes.length) return { text: 'Nothing was changed: every one was set so already, or none was approved.' }
          for (const [k, , b] of changes) put(k, b)
          const names = (lang: Lang) => changes.map(([k]) => WORDS[lang][k]).join(', ')
          return {
            text: `Changed in this browser: ${changes.map(([k, a, b]) => `${k}: ${a || '(none)'} -> ${b}`).join('; ')}. (It can be undone in one step.)`,
            undo: { label: { en: WORDS.en.step.replace('{names}', names('en')), ko: WORDS.ko.step.replace('{names}', names('ko')) },
                    changes: changes.map(([name, before, after]) => ({ k: 'page', name, before, after })) },
          }
        },
      },
    },
    // (askcat's @app.undo hands a page's step here: each one back as it was (undo), or as it was set (redo); one changed since is left)
    undo: (changes, direction) => {
      let done = 0
      const skipped: { id: string; why: string }[] = []
      const now = pageSettingsNow()
      for (const c of (direction === 'undo' ? [...changes].reverse() : changes) as { k?: string; name?: Name; before?: string; after?: string }[]) {
        const name = c?.name
        if (c?.k !== 'page' || !name || !PAGE_SETTINGS.includes(name) || typeof c.before !== 'string' || typeof c.after !== 'string') { skipped.push({ id: String(name ?? ''), why: 'not a page setting' }); continue }
        const from = direction === 'undo' ? c.after : c.before, to = direction === 'undo' ? c.before : c.after
        if (now[name] !== from) { skipped.push({ id: name, why: 'changed since in this browser' }); continue }
        if (name === 'default_model' && to && !modelsNow().models.some((x) => x.id === to)) { skipped.push({ id: name, why: 'that model is no longer here' }); continue }
        put(name, to)
        done++
      }
      return { done, skipped }
    },
  })
}
