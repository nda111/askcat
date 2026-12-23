// askcat: the side (chats, the foot) and the chat. Not connected: the way to connect; connected to a server without askcat: said so.
// The account's chats are the same in its browsers (chats.ts: corecat's sync), and leave this browser, with its secret, when the hub
// says it's signed out (the family's rule, the sync engine's forget()): not when the hub can't be reached.
import { startAsks } from './asks'
import { Button } from '@corecat/ui/components/button'
import { ConfirmHost } from '@corecat/ui/components/confirm'
import { Drawer } from '@corecat/ui/components/drawer'
import { Loading } from '@corecat/ui/components/loading'
import { Toaster } from '@corecat/ui/components/toaster'
import { Tooltips } from '@corecat/ui/components/tooltips'
import { VaultDialog } from '@corecat/ui/components/vault-dialog'
import { DriveHost } from '@corecat/ui/drive'
import { files } from './files'
import { isKey } from '@corecat/ui/lib/keys'
import { transitions } from '@corecat/ui/motion'
import { Menu } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { setAccount } from './api'
import { ChatView } from './Chat'
import { startSync } from './chats'
import { useCompact } from './compact'
import { connect, startHub, useConn } from './hub'
import { currentLang, t, useLang } from './i18n'
import { Logo } from './icons'
import { clearModels, refreshModels } from './models'
import { Sidebar } from './Sidebar'
import { ServerDialog } from './Server'
import { SettingsDialog } from './Settings'
import { PersonalDialog } from './Personal'
import { UsageDialog } from './Usage'
import { TrashDialog } from './Trash'
import { MemoryDialog, PurgeHost } from './Memory'
import { closeMemory, closePersonal, closeServer, closeSettings, closeTrash, closeUsage, useUi } from './ui'
import { toast } from 'sonner'
import { openSettings } from './ui'

export function App() {
  useLang()
  const conn = useConn(), compact = useCompact(), [drawer, setDrawer] = useState(false)
  useEffect(() => { void startHub() }, [])
  const user = conn.hub.user?.id ?? 0, here = !!conn.hub.apps.askcat
  const connected = !!conn.hub.server && !!user && here
  useEffect(() => {
    setAccount(user)
    if (connected) { void refreshModels(); startAsks() } else clearModels()
  }, [user, connected])
  // (it follows the connection from then on: another account, signed out)
  // (started signed out too: the engine then forgets what an account left here)
  useEffect(() => { if (conn.loaded && conn.hub.hub && (here || !conn.hub.server)) void startSync() }, [conn.loaded, conn.hub.hub, here, conn.hub.server])
  useEffect(() => {
    const again = () => { if (connected && document.visibilityState === 'visible') void refreshModels() }
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [connected])
  useEffect(() => { if (!compact) setDrawer(false) }, [compact])
  // (#device or #device/CODE: a program's sign-in (askcat login) to approve, in Settings → Tokens for agents; the code taken out of the address)
  useEffect(() => {
    if (!connected) return
    const look = () => {
      const m = /^#device(?:\/([A-Za-z-]{1,12}))?$/.exec(location.hash)
      if (!m) return
      history.replaceState(history.state, '', `${location.pathname}${location.search}`)
      openSettings(`device:${(m[1] ?? '').toUpperCase()}`)
    }
    look()
    addEventListener('hashchange', look)
    return () => removeEventListener('hashchange', look)
  }, [connected])
  // (Ctrl+Shift+F: the panel's search, whatever has the focus; the panel in a drawer, that opened first, its search once it's there)
  const seek = useRef(false), toSearch = () => { const f = document.querySelector<HTMLInputElement>('#chat-search'); f?.focus(); f?.select() }
  useEffect(() => {
    if (!connected) return
    const search = () => { if (compact && !drawer) { seek.current = true; setDrawer(true) } else toSearch() }
    const keys = (e: KeyboardEvent) => { if (isKey(e, { key: 'f', ctrl: true, shift: true }) && !document.querySelector('[role=dialog][data-state=open]')) { e.preventDefault(); search() } }
    addEventListener('keydown', keys); addEventListener('askcat:search', search)
    return () => { removeEventListener('keydown', keys); removeEventListener('askcat:search', search) }
  }, [connected, compact, drawer])
  useEffect(() => { if (drawer && seek.current) { seek.current = false; toSearch() } }, [drawer])
  if (!conn.loaded) return <Loading cover label="askcat" />
  return (
    <div className="flex h-dvh overflow-hidden">
      {!compact && <aside className="w-64 shrink-0 border-r"><Sidebar connected={connected} /></aside>}
      {compact && <Drawer open={drawer} onOpen={() => setDrawer(true)} onClose={() => setDrawer(false)} label={t('menu')}>{() => <Sidebar connected={connected} onPicked={() => setDrawer(false)} />}</Drawer>}
      <main className="flex min-w-0 flex-1 flex-col">
        {connected ? <ChatView compact={compact} onMenu={() => setDrawer(true)} /> : (
          <>
            {compact && <header className="flex h-12 shrink-0 items-center px-3"><Button variant="ghost" size="icon" aria-label={t('menu')} onClick={() => setDrawer(true)}><Menu /></Button></header>}
            <Welcome hub={conn.hub.hub} absent={!!conn.hub.server && !!user && !here} />
          </>
        )}
      </main>
      {/* (the dialogs opened from anywhere: once in the page, so a phone's drawer closing, or the window narrowing, keeps them as they are) */}
      {connected && <Dialogs admin={!!conn.me?.admin} />}
      <VaultDialog lang={currentLang()} />
      {connected && <DriveHost files={files} lang={currentLang()} />}
      <Toaster /><Tooltips /><ConfirmHost lang={currentLang()} />
    </div>
  )
}

function Dialogs({ admin }: { admin: boolean }) {
  const ui = useUi()
  return (
    <>
      <SettingsDialog open={ui.settings} preset={ui.preset} onClose={closeSettings} admin={admin} />
      {admin && <ServerDialog open={ui.server} onClose={closeServer} />}
      <PersonalDialog open={ui.personal} onClose={closePersonal} />
      <UsageDialog open={ui.usage} onClose={closeUsage} />
      <TrashDialog open={ui.trash} onClose={closeTrash} />
      <MemoryDialog open={ui.memory} onClose={closeMemory} /><PurgeHost />
    </>
  )
}

function Welcome({ hub, absent }: { hub: boolean; absent: boolean }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={transitions.base} className="m-auto grid max-w-md gap-4 p-8 text-center" id={absent ? 'absent' : 'welcome'}>
      <Logo className="text-primary mx-auto size-14" />
      <h1 className="text-xl font-semibold text-balance break-keep">{t(absent ? 'absentTitle' : 'connectTitle')}</h1>
      <p className="text-muted-foreground text-balance break-keep">{absent ? t('absentText') : hub ? t('connectText') : t('noHub')}</p>
      {hub && !absent && <Button className="justify-self-center" onClick={connect} id="connect">{t('connect')}</Button>}
    </motion.div>
  )
}
