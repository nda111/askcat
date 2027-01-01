// An answer without the summary's lead-in, should a model have written it out (task 48): the server takes it out of answers as they come
// (summary.py, Unheaded); answers kept before that are shown without it here. The same lines as the server's: at the start of a line, with its
// Markdown around it, the old bracketed one and its kin (a bracket that says it's a summary of the earlier conversation, in English or
// Korean), the old one without its brackets, the new heading ("Earlier in this chat (summary):") and its Korean, and the line under it;
// and the time askcat puts above a question ("[Time: …]"), copied into an answer.

const MARK = String.raw`[ \t]*(?:[#>*_]+[ \t]*)*`
const BRACKET = new RegExp(String.raw`^${MARK}\[([^\]\n]{0,600})\][*_]*[ \t]*`)
const SUMMARY = /summary|summarised|summarized|요약/i
const EARLIER = /earlier|before|previous|askcat|conversation|chat|앞부분|앞선|이전|초반|대화|채팅/i
const BARE = new RegExp(String.raw`^${MARK}summary of the earlier part of this conversation\b[^\n]*`, 'i')
const HEADING = new RegExp(String.raw`^${MARK}(?:earlier in this (?:chat|conversation)|(?:이\s*)?(?:채팅|대화)(?:의)?\s*(?:앞부분|초반|이전\s*부분)|(?:앞선|이전|앞의)\s*(?:채팅|대화)(?:\s*내용)?)`
  + String.raw`\s*(?:\(\s*(?:a\s+)?(?:summary|요약)\s*\)|（\s*요약\s*）)\s*[:：]?[*_]*[ \t]*$`, 'i')
const SAID = 'the messages before those that follow are'  // (summary.py's LEAD_SAID, its start)
// (and the time askcat puts above a question, should a model have copied it: summary.py's _TIME)
const TIME = new RegExp(String.raw`^${MARK}\[\\?(?:[Tt]ime|TIME|시간|현재 시각|현재 시간|시각)\s*[:：][^\]\n]{0,200}\][*_]*[ \t]*`)

/** How much of a line's start is a lead-in: 0, none */
function leadOf(line: string): number {
  let m = BRACKET.exec(line)
  if (m && SUMMARY.test(m[1]!) && EARLIER.test(m[1]!)) return m[0].length
  m = TIME.exec(line)
  if (m) return m[0].length
  m = BARE.exec(line)
  if (m && m[0].toLowerCase().includes('askcat')) return m[0].length
  if (HEADING.test(line) || line.trim().toLowerCase().startsWith(SAID)) return line.length
  return 0
}

export function unheaded(text: string): string {
  if (!text || !/summary|요약|earlier in this|앞부분|time\s*:|시간\s*:|시각\s*:/i.test(text)) return text
  const out: string[] = []
  let cut = false, afterCut = false
  for (let line of text.split('\n')) {
    const n = leadOf(line)
    if (n) {
      line = line.slice(n).trimStart(); cut = true; afterCut = !line
      if (!line) continue
    }
    else if (afterCut && !line.trim() && (!out.length || !out[out.length - 1]!.trim())) continue
    else afterCut = false
    out.push(line)
  }
  return cut ? out.join('\n') : text
}
