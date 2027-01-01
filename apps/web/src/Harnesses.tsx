// Settings › Other programs → Claude Code and Codex (task 51): they stay outside askcat's own launcher, and reach the apps through
// askcat-mcp. The lines to add it to their settings, each to copy (folded: How to set up); placeholders only (the server's address and a
// token are the person's to put in). Beside it, the CSW Studio skill to download.
import { Button } from '@corecat/ui/components/button'
import { Copy, Download, SquareTerminal } from 'lucide-react'
import { Scroll } from './scrolls'
import { downloadCswSkill } from './skills'
import { toast } from 'sonner'
import { t } from './i18n'
import { More, Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)

export const HARNESS_LINES = {
  install: ['uv tool install askcat-mcp', 'askcat login'],
  add: ['claude mcp add --scope user askcat -- askcat-mcp', 'codex mcp add askcat -- askcat-mcp'],
  token: [
    'claude mcp add --scope user askcat -e ASKCAT_SERVER=https://your-server.example -e ASKCAT_TOKEN=YOUR_TOKEN -- askcat-mcp',
    'codex mcp add askcat --env ASKCAT_SERVER=https://your-server.example --env ASKCAT_TOKEN=YOUR_TOKEN -- askcat-mcp',
  ],
}

function Lines({ id, lines }: { id: string; lines: string[] }) {
  const text = lines.join('\n')
  return (
    <div className="bg-muted/50 flex items-start gap-2 rounded-lg border px-3 py-2" data-lines={id}>
      <Scroll sideways className="min-w-0 flex-1"><pre className="w-max pb-1.5 text-xs leading-relaxed"><code>{text}</code></pre></Scroll>
      <Button size="icon-sm" variant="ghost" aria-label={t('copy')} title={t('copy')} onClick={() => void navigator.clipboard.writeText(text).then(() => toast.success(t('copied')), fail)}><Copy /></Button>
    </div>
  )
}

export function HarnessesSection() {
  return (
    <Section id="harnesses" icon={<SquareTerminal />} title={t('harnessesTitle')} text={t('harnessesText')}>
      <More id="harnesses-how" label={t('harnessesHow')}>
        <div className="flex flex-col gap-2.5">
          <p className="text-xs break-keep">{t('harnessesInstall')}</p>
          <Lines id="install" lines={HARNESS_LINES.install} />
          <p className="text-xs break-keep">{t('harnessesAdd')}</p>
          <Lines id="add" lines={HARNESS_LINES.add} />
          <p className="text-muted-foreground text-xs break-keep">{t('harnessesToken')}</p>
          <Lines id="token" lines={HARNESS_LINES.token} />
        </div>
      </More>
    </Section>
  )
}

/** The CSW Studio skill, for Claude Code, Codex and OpenCode: `askcat code` puts it in place for each run; or downloaded, to keep */
export function CswSkill() {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2" id="skill-csw">
      <div className="min-w-0 flex-1"><p className="text-sm font-medium">{t('skillCsw')}</p><p className="text-muted-foreground text-xs break-keep">{t('skillCswText')}</p></div>
      <Button size="sm" variant="outline" id="skill-csw-download" onClick={() => void downloadCswSkill().catch(fail)}><Download />{t('skillCswDownload')}</Button>
    </div>
  )
}
