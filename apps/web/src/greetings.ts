// The greeting over a new, empty chat: one of these, picked at random as the chat is opened (some only at a time of day), with the
// person's name to go by (else their username). Written here, never asked of a model.
import { currentLang } from './i18n'

type When = 'morning' | 'afternoon' | 'evening' | 'night'
type Greeting = { text: string; when?: When }

const en: Greeting[] = [
  { text: 'What shall we look into, {name}?' },
  { text: 'Where should we start, {name}?' },
  { text: 'What’s on your mind, {name}?' },
  { text: 'Ask me anything, {name}.' },
  { text: 'What are you curious about today, {name}?' },
  { text: 'Ready when you are, {name}.' },
  { text: 'Good morning, {name}. What’s first?', when: 'morning' },
  { text: 'Morning, {name}. What can I help with?', when: 'morning' },
  { text: 'Good afternoon, {name}. What’s next?', when: 'afternoon' },
  { text: 'Good evening, {name}. What shall we work on?', when: 'evening' },
  { text: 'Up late, {name}? What can I help with?', when: 'night' },
  { text: 'A quiet hour, {name}. What shall we think about?', when: 'night' },
]

const ko: Greeting[] = [
  { text: '{name}님, 무엇을 알아볼까요?' },
  { text: '{name}님, 어디서부터 시작할까요?' },
  { text: '{name}님, 무엇이든 물어보세요.' },
  { text: '{name}님, 오늘은 무엇이 궁금하세요?' },
  { text: '{name}님, 어떤 이야기를 나눠 볼까요?' },
  { text: '{name}님, 준비됐어요. 무엇을 할까요?' },
  { text: '좋은 아침이에요, {name}님. 무엇부터 할까요?', when: 'morning' },
  { text: '{name}님, 상쾌한 아침이에요. 무엇을 도와드릴까요?', when: 'morning' },
  { text: '{name}님, 좋은 오후예요. 다음은 무엇인가요?', when: 'afternoon' },
  { text: '{name}님, 좋은 저녁이에요. 무엇을 해 볼까요?', when: 'evening' },
  { text: '{name}님, 늦은 시간이네요. 무엇을 도와드릴까요?', when: 'night' },
  { text: '{name}님, 조용한 밤이에요. 무엇을 생각해 볼까요?', when: 'night' },
]

const whenOf = (hour: number): When => (hour >= 5 && hour < 12 ? 'morning' : hour >= 12 && hour < 18 ? 'afternoon' : hour >= 18 && hour < 23 ? 'evening' : 'night')

/** A greeting's index for now (kept by the caller for as long as the chat's open), and the text for it in the page's language */
export function pickGreeting(now = new Date()): number {
  const when = whenOf(now.getHours())
  const fits = en.map((g, i) => [g, i] as const).filter(([g]) => !g.when || g.when === when)
  return fits[Math.floor(Math.random() * fits.length)]![1]
}
export const greeting = (i: number, name: string) => ((currentLang() === 'ko' ? ko : en)[i] ?? en[0]!).text.replace('{name}', name)
