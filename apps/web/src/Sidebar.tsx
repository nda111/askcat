// The side, as the other apps': askcat's name at the top, New chat, the chats (newest first), and the foot every app has (Install the
// app, What's new, Account, Language, Settings, About).
import { AccountButton, AccountDialog } from '@corecat/ui/account'
import { ChoiceMenu } from '@corecat/ui/components/choice-menu'
import { motion } from 'motion/react'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { SIDE_LABEL, SIDE_ROW, SideFoot, SideHead, SideRow } from '@corecat/ui/components/app-sidebar'
import { Languages, SquarePen } from 'lucide-react'
import { useRef, useState, type KeyboardEvent } from 'react'
import { toast } from 'sonner'
import { AboutDialog } from './About'
import { forgetKeysHere } from './api'
import { openChat, useChats } from './chats'
import { ChatList } from './ChatList'
import { connect, hubName, manageUrl, photo, useConn } from './hub'
import { currentLang, LANGS, setLang, t, useLang } from './i18n'
import { Logo, Wordmark } from './icons'
import { install, useInstallable } from './install'
import { NEWS, RELEASES } from './news'
import { SearchBox } from './SearchBox'
import { openSettings } from './ui'
import { UsageChip } from './Usage'

export function Sidebar({ connected, onPicked }: { connected: boolean; /** one chosen, or a dialog opened from it (in a drawer: it closes, the dialog taking the focus) */ onPicked?: () => void }) {
  const conn = useConn(), lang = useLang(), c = useChats(), installable = useInstallable()
  const [account, setAccount] = useState(false), [about, setAbout] = useState(false)
  const to = (id: string | null) => { openChat(id); onPicked?.() }
  return (
    <nav aria-label={t('chats')} className="bg-muted flex h-full min-h-0 flex-col">
      {/* (the name with its Beta: corecat's head takes words, and draws what it's given in its own span, in 1.8.0 as in 1.12) */}
      <SideHead logo={<Logo />} name={<Wordmark /> as unknown as string} className="relative">{connected && <SearchBox />}</SideHead>
      {connected && (
        <div className="px-2 pt-1 pb-2">
          <SideRow id="new-chat" icon={<SquarePen />} label={t('newChat')} active={c.open === null && !c.tempNew} onClick={() => to(null)} />
        </div>
      )}
      <ScrollArea slim className="flex-1">
        {connected && <ChatList onPicked={onPicked} />}
      </ScrollArea>
      <div className="flex shrink-0 flex-col gap-0.5 border-t px-2 py-2">
        <SideFoot lang={currentLang()} news={NEWS} releases={RELEASES}
          install={installable ? () => void install().then((done) => { if (done) toast.success(t('installed')) }) : null}
          account={conn.hub.hub ? (
            <div className="flex items-center gap-1">
              <div className="min-w-0 flex-1"><AccountButton conn={conn} lang={currentLang()} photo={photo} onOpen={() => { setAccount(true); onPicked?.() }} className={SIDE_ROW} labelClassName={SIDE_LABEL} /></div>
              {connected && <UsageChip />}
            </div>
          ) : null}
          language={(
            <ChoiceMenu fit label={t('language')} value={lang} options={[{ value: 'auto', label: t('languageAuto') }, ...LANGS]} onChange={setLang}>
              <SideRow id="language" icon={<Languages />} label={LANGS.find((l) => l.value === currentLang())!.label} />
            </ChoiceMenu>
          )}
          settings={connected ? () => { openSettings(); onPicked?.() } : null}
          about={() => { setAbout(true); onPicked?.() }} />
        <AccountDialog open={account} onClose={() => setAccount(false)} conn={conn} lang={currentLang()} app="askcat" logo={<Logo className="text-primary size-[22px] shrink-0" />}
          intro={t('accountIntro')} photo={photo} onConnect={connect} hubName={hubName()} manageUrl={manageUrl()} onDisconnect={forgetKeysHere} />
        <AboutDialog open={about} onClose={() => setAbout(false)} />
      </div>
    </nav>
  )
}

/** A chat's name, written in its row's place: Enter keeps it, Escape or leaving it as it was */
export function NameField({ start, onDone, className }: { start: string; onDone: (name: string | null) => void; className?: string }) {
  const [v, setV] = useState(start), done = useRef(false)
  const end = (name: string | null) => { if (!done.current) { done.current = true; onDone(name === null ? null : name.trim() || start) } }
  const keys = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); end(v) }
    if (e.key === 'Escape') { e.preventDefault(); end(null) }
  }
  return (
    <motion.input autoFocus value={v} onChange={(e) => setV(e.target.value.slice(0, 120))} onKeyDown={keys} onBlur={() => end(v)} onFocus={(e) => e.target.select()}
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.18 }}
      aria-label={t('chatName')} data-naming="" className={className ?? 'bg-card border-primary/60 h-9 w-full rounded-md border px-3 text-sm outline-none'} />
  )
}
