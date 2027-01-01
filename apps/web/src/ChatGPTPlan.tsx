// The account's own ChatGPT plan (Sign in with ChatGPT, askcat_server/chatgpt.py), as OpenAI's guidelines ask (developers.openai.com/siwc/ui-ux-guidelines):
// "Continue with ChatGPT" (in the page's language) with ChatGPT's logo; the first time, "You're using your ChatGPT plan" with "Got it"; "Using ChatGPT plan" by the model,
// with Manage usage; a usage limit said with Manage usage first. The plan is kept apart from keys and the server's own models in every place.
// Signing in from another device: OpenAI sends the browser back to 127.0.0.1 (the server's own computer). There the server finishes it by
// itself; anywhere else that page can't be reached, and its address is pasted here (the server checks it).
import { Button } from '@corecat/ui/components/button'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { cn } from 'cn'
import { ExternalLink, LockOpen } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { MANAGE_USAGE, planCancel, planCheck, planDisconnect, planOpenHere, planPaste, planResume, planSeal, planStart, planWelcomed, type Plan, type PlanStep } from './api'
import { t, type TextKey } from './i18n'
import { refreshModels, setPlan, useModels } from './models'
import { Section } from './Settings'
import { openSettings } from './ui'

const fail = (e: unknown) => toast.error((e as Error).message)

/** ChatGPT's logo, as OpenAI gives it for its sign-in buttons (developers.openai.com/assets/siwc/sign-in-buttons), in the text's colour */
export function ChatGPTLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 21 21" aria-hidden className={cn('size-[1.25em] shrink-0', className)} fill="currentColor">
      <path d="M11.8102 19.1625C11.2327 19.1625 10.6841 19.0528 10.1643 18.8334C9.64459 18.6139 9.18259 18.3078 8.77834 17.9151C8.33944 18.0653 7.88322 18.1404 7.40967 18.1404C6.63582 18.1404 5.91972 17.9498 5.26137 17.5686C4.60302 17.1875 4.07172 16.6677 3.66747 16.0094C3.27477 15.351 3.07842 14.6176 3.07842 13.8091C3.07842 13.4742 3.12462 13.1103 3.21702 12.7176C2.75502 12.2903 2.39697 11.7994 2.14287 11.245C1.88877 10.679 1.76172 10.09 1.76172 9.47785C1.76172 8.85415 1.89454 8.25355 2.16019 7.67605C2.42584 7.09855 2.79544 6.6019 3.26899 6.1861C3.75409 5.75875 4.31427 5.46422 4.94952 5.30252C5.07657 4.64417 5.34222 4.05512 5.74647 3.53537C6.16227 3.00407 6.67047 2.58827 7.27107 2.28797C7.87167 1.98767 8.51269 1.83752 9.19414 1.83752C9.77164 1.83752 10.3203 1.94725 10.84 2.1667C11.3598 2.38615 11.8218 2.69222 12.226 3.08492C12.6649 2.93477 13.1211 2.8597 13.5947 2.8597C14.3685 2.8597 15.0846 3.05027 15.743 3.43142C16.4013 3.81257 16.9269 4.33232 17.3196 4.99067C17.7238 5.64902 17.9259 6.38245 17.9259 7.19095C17.9259 7.5259 17.8797 7.88973 17.7873 8.28242C18.2493 8.70977 18.6074 9.20643 18.8615 9.77238C19.1156 10.3268 19.2426 10.91 19.2426 11.5222C19.2426 12.1459 19.1098 12.7465 18.8442 13.324C18.5785 13.9015 18.2031 14.4039 17.718 14.8313C17.2445 15.2471 16.6901 15.5358 16.0548 15.6975C15.9278 16.3559 15.6564 16.9449 15.2406 17.4647C14.8363 17.996 14.3339 18.4118 13.7333 18.7121C13.1327 19.0124 12.4917 19.1625 11.8102 19.1625ZM7.53094 16.9969C8.10844 16.9969 8.61087 16.8756 9.03822 16.6331L12.2953 14.762C12.4108 14.6811 12.4686 14.5714 12.4686 14.4328V12.9429L8.27592 15.351C8.02182 15.5012 7.76772 15.5012 7.51362 15.351L4.23919 13.4626C4.23919 13.4973 4.23342 13.5377 4.22187 13.5839C4.22187 13.6301 4.22187 13.6994 4.22187 13.7918C4.22187 14.3808 4.36047 14.9237 4.63767 15.4203C4.92642 15.9054 5.32489 16.2866 5.83309 16.5638C6.34129 16.8525 6.90724 16.9969 7.53094 16.9969ZM7.70419 14.1729C7.77349 14.2076 7.83702 14.2249 7.89477 14.2249C7.95252 14.2249 8.01027 14.2076 8.06802 14.1729L9.36739 13.4279L5.19207 11.0024C4.93797 10.8523 4.81092 10.6271 4.81092 10.3268V6.56725C4.23342 6.82135 3.77142 7.21405 3.42492 7.74535C3.07842 8.2651 2.90517 8.8426 2.90517 9.47785C2.90517 10.0438 3.04954 10.5866 3.33829 11.1064C3.62704 11.6261 4.00242 12.0189 4.46442 12.2845L7.70419 14.1729ZM11.8102 18.0191C12.4224 18.0191 12.9768 17.8805 13.4734 17.6033C13.9701 17.3261 14.3628 16.9449 14.6515 16.4598C14.9403 15.9747 15.0846 15.4319 15.0846 14.8313V11.0891C15.0846 10.9505 15.0269 10.8465 14.9114 10.7772L13.5947 10.0149V14.8486C13.5947 15.1489 13.4676 15.3741 13.2135 15.5243L9.93912 17.4127C10.5051 17.817 11.1288 18.0191 11.8102 18.0191ZM12.4686 11.6781V9.32192L10.5108 8.21312L8.53579 9.32192V11.6781L10.5108 12.7869L12.4686 11.6781ZM7.40967 6.15145C7.40967 5.85115 7.53672 5.62592 7.79082 5.47577L11.0652 3.58735C10.4993 3.1831 9.87559 2.98097 9.19414 2.98097C8.58199 2.98097 8.02759 3.11957 7.53094 3.39677C7.03429 3.67397 6.64159 4.05512 6.35284 4.54022C6.07564 5.02532 5.93704 5.56817 5.93704 6.16878V9.89365C5.93704 10.0323 5.99479 10.142 6.11029 10.2228L7.40967 10.9851V6.15145ZM16.2108 14.4328C16.7883 14.1787 17.2445 13.786 17.5794 13.2547C17.9259 12.7234 18.0992 12.1459 18.0992 11.5222C18.0992 10.9562 17.9548 10.4134 17.6661 9.89365C17.3773 9.3739 17.0019 8.9812 16.5399 8.71555L13.3002 6.84445C13.2309 6.79825 13.1673 6.78092 13.1096 6.79248C13.0518 6.79248 12.9941 6.8098 12.9363 6.84445L11.637 7.5721L15.8296 10.0149C15.9567 10.0842 16.0491 10.1766 16.1068 10.2921C16.1761 10.3961 16.2108 10.5231 16.2108 10.6733V14.4328ZM12.7284 5.6317C12.9825 5.47 13.2366 5.47 13.4907 5.6317L16.7825 7.55477C16.7825 7.47393 16.7825 7.36997 16.7825 7.24292C16.7825 6.68852 16.6439 6.163 16.3667 5.66635C16.101 5.15815 15.7141 4.7539 15.2059 4.4536C14.7093 4.1533 14.1318 4.00315 13.4734 4.00315C12.8959 4.00315 12.3935 4.12442 11.9661 4.36697L8.70904 6.23808C8.59354 6.31892 8.53579 6.42865 8.53579 6.56725V8.0572L12.7284 5.6317Z" />
    </svg>
  )
}

/** "Continue with ChatGPT": OpenAI's approved button (black, white logo). Its words: OpenAI's recommended label, in the page's language
 *  (developers.openai.com/siwc/website, read 2026-12-29, recommends the label and says nothing of other languages: in Korean, "ChatGPT로 계속하기") */
export function ContinueWithChatGPT({ onClick, disabled, id = 'chatgpt-continue' }: { onClick: () => void; disabled?: boolean; id?: string }) {
  return (
    <button type="button" id={id} data-oai-siwc-button="" disabled={disabled} onClick={onClick}
      className="inline-flex h-[45px] w-[242px] max-w-full items-center justify-center gap-3 rounded-[12px] bg-black px-5 text-[15px] leading-[18px] font-medium text-white outline-none transition-opacity hover:opacity-90 focus-visible:ring-[3px] focus-visible:ring-black/40 disabled:opacity-50 dark:ring-1 dark:ring-white/25">
      <ChatGPTLogo className="size-[21px]" />
      <span>{t('continueWithChatGPT')}</span>
    </button>
  )
}

export const ManageUsage = ({ primary = false, id }: { primary?: boolean; id?: string }) => (
  <a href={MANAGE_USAGE} target="_blank" rel="noopener noreferrer" id={id} data-manage-usage=""
    className={primary ? 'bg-primary text-primary-foreground inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-sm font-medium hover:opacity-90' : 'text-primary fades-underline inline-flex items-center gap-1 rounded-xs outline-none'}>
    {t('manageUsage')}<ExternalLink className="size-3.5" />
  </a>
)

const STEP_WORD: Record<string, TextKey> = { expired: 'planErrExpired', state: 'planErrState', used: 'planErrUsed', denied: 'planErrDenied', refused: 'planErrRefused', incomplete: 'planErrIncomplete',
  client: 'planErrClient', other: 'planErrOther', identity: 'planErrIdentity', unreachable: 'planErrUnreachable', pasted: 'planErrPasted' }

/** After signing in: the key locked with the vault for the other browsers (asked), then, the first time, "You're using your ChatGPT plan" */
async function signedIn(r: PlanStep, welcome: () => void) {
  if (r.seal && !(await planSeal(r.seal).catch(() => false))) toast(t('planNoVault'))
  void refreshModels()
  if (!r.welcomed) welcome()
}

/** A sign-in under way: the page OpenAI's sign-in is on, opened; a box for the address it lands on, when that's on another device */
function SigningIn({ another, onEnd, onWelcome }: { another: boolean; onEnd: () => void; onWelcome: () => void }) {
  const [att, setAtt] = useState<{ attempt: string; url: string; redirect: string } | null>(null), [said, setSaid] = useState(''), [address, setAddress] = useState(''), [busy, setBusy] = useState(false)
  const over = useRef(false), tab = useRef<Window | null>(null)
  useEffect(() => {
    // (the tab opened at once, as the press's own: a browser blocks one opened after waiting)
    tab.current = window.open('', '_blank')
    if (tab.current) tab.current.opener = null
    let timer = 0
    void planStart(another).then((a) => {
      if (over.current) { void planCancel(a.attempt); return }
      setAtt(a)
      if (tab.current) tab.current.location.href = a.url
      else window.open(a.url, '_blank', 'noopener')
      const poll = async () => {
        if (over.current) return
        try {
          const r = await planCheck(a.attempt)
          if (r.step === 'done') { over.current = true; onEnd(); await signedIn(r, onWelcome); return }
          if (r.step === 'failed') { over.current = true; setSaid(r.error ?? 'refused'); return }
        } catch { /* (asked again) */ }
        timer = window.setTimeout(() => void poll(), 1500)
      }
      timer = window.setTimeout(() => void poll(), 1500)
    }, (e: Error) => { tab.current?.close(); over.current = true; toast.error(e.message); onEnd() })
    return () => { over.current = true; clearTimeout(timer) }
  }, [])
  const cancel = () => { over.current = true; if (att) void planCancel(att.attempt); onEnd() }
  const finish = async () => {
    if (!att) return
    setBusy(true)
    try {
      const r = await planPaste(att.attempt, address)
      if (r.step === 'done') { over.current = true; onEnd(); await signedIn(r, onWelcome) }
      else if (r.step === 'failed') { over.current = true; setSaid(r.error ?? 'refused') }
      else setSaid(r.error ?? 'pasted')
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const failed = over.current && !!said
  return (
    <div className="bg-muted/50 grid gap-2.5 rounded-lg border p-3 text-sm" id="chatgpt-signing-in" aria-live="polite">
      {!failed && <>
        <p className="font-medium">{t('planWaiting')}</p>
        <ol className="text-muted-foreground grid list-decimal gap-1.5 pl-5 text-xs break-keep">
          <li>{t('planStep1')} {att && <a href={att.url} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline" id="chatgpt-open-again">{t('planOpenAgain')}</a>}</li>
          <li>{t('planStep2')}</li>
          <li>{t('planStep3')} <code className="bg-background rounded px-1 font-mono text-[11px] break-all" id="chatgpt-looks-like">{att ? `${att.redirect}?code=…&state=…` : 'http://127.0.0.1:…/auth/callback?code=…'}</code></li>
        </ol>
        <div className="flex gap-2">
          <Input id="chatgpt-address" value={address} onChange={(e) => { setAddress(e.target.value); setSaid('') }} placeholder="http://127.0.0.1:…/auth/callback?code=…" aria-label={t('planPasteHere')} autoComplete="off" spellCheck={false} className="font-mono text-xs" />
          <Button id="chatgpt-finish" disabled={!att || !address.trim() || busy} onClick={() => void finish()}>{t('planFinish')}</Button>
        </div>
        <Grows when={!!said} gap={0}><p className="text-destructive text-xs" role="alert" id="chatgpt-paste-error">{said && t(STEP_WORD[said] ?? 'planErrRefused')}</p></Grows>
      </>}
      {failed && <p className="text-destructive text-xs" role="alert" id="chatgpt-failed">{t(STEP_WORD[said] ?? 'planErrRefused')}</p>}
      <Button variant="ghost" size="sm" className="justify-self-end" id="chatgpt-cancel" onClick={failed ? onEnd : cancel}>{failed ? t('close') : t('cancel')}</Button>
    </div>
  )
}

/** "You're using your ChatGPT plan", once, after the first sign-in */
export function PlanWelcome({ open, onClose }: { open: boolean; onClose: () => void }) {
  const done = () => { void planWelcomed().then(() => refreshModels()); onClose() }
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) done() }}>
      <DialogContent id="chatgpt-welcome" aria-describedby="chatgpt-welcome-text" className="sm:max-w-sm">
        <DialogHeader className="items-center text-center">
          <ChatGPTLogo className="mb-1 size-9" />
          <DialogTitle>{t('planWelcomeTitle')}</DialogTitle>
        </DialogHeader>
        <p className="text-muted-foreground text-center text-sm break-keep" id="chatgpt-welcome-text">{t('planWelcomeText')} <ManageUsage /></p>
        <DialogFooter><Button className="w-full" id="chatgpt-got-it" onClick={done}>{t('gotIt')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Settings: the account's own ChatGPT plan (only where the server offers it, or one is there to be disconnected) */
export function PlanSection({ focus }: { focus?: boolean }) {
  const m = useModels(), p = m.plan, [signing, setSigning] = useState<null | { another: boolean }>(null), [welcome, setWelcome] = useState(false), at = useRef<HTMLElement>(null)
  useEffect(() => { if (focus && at.current) at.current.scrollIntoView({ block: 'nearest' }) }, [focus, !!p])
  if (!p || (!p.allowed && !p.connected)) return null
  const disconnect = async () => {
    if (!await confirm({ title: t('planDisconnectTitle'), text: t('planDisconnectText'), ok: t('planDisconnect'), danger: true })) return
    try {
      if (!p.here && p.sealed) await planOpenHere(p).catch(() => false)  // (opened first if it can be: else it can't be ended at OpenAI from here)
      const r = await planDisconnect()
      if (r.revoked) toast.success(t('planDisconnected'))
      else toast.warning(t('planNotRevoked'), { duration: 12_000, action: { label: t('planChatGPTSettings'), onClick: () => window.open(MANAGE_USAGE, '_blank', 'noopener') } })
    } catch (e) { fail(e) }
    void refreshModels()
  }
  const openHere = async () => { try { if (await planOpenHere(p)) { toast.success(t('opened')); void refreshModels() } } catch (e) { fail(e) } }
  const resume = async () => { try { setPlan(await planResume()); void refreshModels() } catch (e) { fail(e) } }
  const begin = (another = false) => setSigning({ another })
  return (
    <section ref={at} id="chatgpt-plan" className="flex flex-col gap-3" data-connected={p.connected ? '' : undefined} data-state={p.state}>
      <Section id="chatgpt-plan-head" icon={<ChatGPTLogo />} title={t('planTitle')} text={t('planText')} more={t('planMore')}>
        {p.connected ? (
          <div className="grid gap-2 rounded-lg border px-3 py-2.5 text-sm">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="min-w-0 flex-1 truncate" id="chatgpt-who">{t('planSignedInAs', { who: p.email || p.name || 'ChatGPT' })}</span>
              <ManageUsage id="chatgpt-manage" />
            </div>
            {!p.allowed && <p className="text-muted-foreground text-xs break-keep" id="chatgpt-off">{t('planOffHere')}</p>}
            {p.state === 'limit' && (
              <div className="grid gap-2" id="chatgpt-limit" role="status">
                <p className="text-xs break-keep"><b>{t('planLimitTitle')}</b> {t('planLimitText')}</p>
                <div className="flex flex-wrap gap-2"><ManageUsage primary /><Button size="sm" variant="outline" id="chatgpt-resume" onClick={() => void resume()}>{t('planAskAgain')}</Button></div>
              </div>
            )}
            {p.state === 'ineligible' && <p className="text-xs break-keep" id="chatgpt-ineligible">{t('planIneligible')}</p>}
            {p.state === 'noplan' && <p className="text-xs break-keep" id="chatgpt-noplan">{t('planNoPlan')}</p>}
            {!p.here && (p.sealed
              ? <div className="flex flex-wrap items-center gap-2 text-xs"><span className="text-muted-foreground">{t('planNotHere')}</span><Button size="sm" variant="outline" id="chatgpt-open-here" onClick={() => void openHere()}><LockOpen />{t('openHere')}</Button></div>
              : <p className="text-muted-foreground text-xs break-keep" id="chatgpt-not-here">{t('planNotHereNoVault')}</p>)}
            {p.allowed && (!p.here || p.state === 'noplan') && !signing && <ContinueWithChatGPT onClick={() => begin()} />}
            <div className="flex flex-wrap justify-end gap-2">
              {p.allowed && !signing && <Button size="sm" variant="ghost" id="chatgpt-another" onClick={() => begin(true)}>{t('planAnother')}</Button>}
              <Button size="sm" variant="outline" id="chatgpt-disconnect" onClick={() => void disconnect()}>{t('planDisconnect')}</Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-2">
            {p.state === 'signin' && <p className="text-xs break-keep" id="chatgpt-again">{t('planSignInAgain')}</p>}
            {!signing && <ContinueWithChatGPT onClick={() => begin()} />}
          </div>
        )}
        <Grows when={!!signing} gap={12}>{signing && <SigningIn another={signing.another} onEnd={() => setSigning(null)} onWelcome={() => setWelcome(true)} />}</Grows>
      </Section>
      <PlanWelcome open={welcome} onClose={() => setWelcome(false)} />
    </section>
  )
}

/** By the model picker, while a model of the plan is chosen: "Using ChatGPT plan", with Manage usage */
export function PlanLine() {
  return (
    <p className="text-muted-foreground flex items-center gap-1.5 px-2 pt-1 text-xs" id="plan-line" role="status">
      <ChatGPTLogo className="text-foreground size-3.5" /><span>{t('usingPlan')}</span><span aria-hidden>·</span><ManageUsage />
    </p>
  )
}

/** The plan's errors, by the first words the server gives each (chatgpt.plan_error) */
export type PlanError = 'limit' | 'ineligible' | 'signin' | 'noplan' | 'here' | 'off' | 'none' | 'other'
export function planErrorOf(error: string | undefined): PlanError | null {
  if (!error?.startsWith('ChatGPT plan: ')) return null
  const e = error.slice(14)
  return e.startsWith('usage limit reached') ? 'limit' : e.startsWith('not available') ? 'ineligible' : e.startsWith('sign in with ChatGPT again') ? 'signin'
    : e.startsWith('plan use wasn') ? 'noplan' : e.startsWith('not opened in this browser') ? 'here' : e.startsWith('not offered') ? 'off' : e.startsWith('not signed in') ? 'none' : 'other'
}

/** An answer the plan didn't give, said in the page's words: a usage limit with Manage usage first (never a time it resets: OpenAI doesn't say) */
export function PlanErrorCard({ error }: { error: string }) {
  const kind = planErrorOf(error)!
  const resume = async () => { try { setPlan(await planResume()); toast(t('planResumed')) } catch (e) { fail(e) } }
  if (kind === 'limit') return (
    <div className="grid max-w-md gap-2 rounded-xl border p-3 text-[0.9em]" role="alert" data-error="" data-plan-error="limit">
      <p className="flex items-center gap-1.5 text-xs font-medium"><ChatGPTLogo />ChatGPT</p>
      <p className="font-semibold">{t('planLimitTitle')}</p>
      <p className="text-muted-foreground text-xs break-keep">{t('planLimitText')}</p>
      <div className="flex flex-wrap gap-2"><ManageUsage primary /><Button size="sm" variant="ghost" onClick={() => void resume()}>{t('planAskAgain')}</Button></div>
    </div>
  )
  const words: Record<Exclude<PlanError, 'limit'>, string> = { ineligible: t('planIneligible'), signin: t('planSignInAgain'), noplan: t('planNoPlan'), here: t('planNotHereSend'), off: t('planOffHere'), none: t('planNone'), other: t('failed', { why: error.slice(14) }) }
  return (
    <div className="text-destructive grid gap-1.5 text-[0.9em]" role="alert" data-error="" data-plan-error={kind}>
      <p className="flex items-center gap-1.5 break-keep"><ChatGPTLogo className="text-foreground" />{words[kind]}</p>
      {(kind === 'signin' || kind === 'noplan' || kind === 'here' || kind === 'none') && <Button size="sm" variant="outline" className="justify-self-start" onClick={() => openSettings('chatgpt')}>{t('planOpenSettings')}</Button>}
    </div>
  )
}
