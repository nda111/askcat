// "What's new" (corecat 1.7.0's bulb in the sidebar's foot): the newest release's news as pages, a picture and a sentence or two each,
// and the earlier ones a line a feature ("Earlier"). The pictures are of invented chats, files and accounts only (public/news, made by
// tests/news_pictures.py, with a fake model), never of anyone's own.
import type { News } from '@corecat/ui/components/whats-new'
import { BookOpenText, Blocks, FileText, MessagesSquare, Plug, ShieldCheck, SquareTerminal } from 'lucide-react'

export const RELEASES = 'https://github.com/nda111/askcat/releases'
export const NEWS: News[] = [
  {
    version: '1.0.0', date: '2027-01-01',
    items: [
      { picture: '/news/1.0.0-models.webp', icon: MessagesSquare,
        en: { title: 'Your own and outside models', text: 'Use the models your server runs, with no key, or add your own keys for OpenAI, Claude, Gemini and others. Your chats stay on your server, the same in every browser.' },
        ko: { title: '내 모델과 바깥 모델', text: '서버가 직접 돌리는 모델은 키 없이 쓰고, OpenAI, Claude, Gemini 같은 서비스는 내 키를 넣어 써요. 대화는 내 서버에 남고, 어느 브라우저에서나 똑같아요.' } },
      { picture: '/news/1.0.0-tools.webp', icon: Blocks,
        en: { title: 'Your apps’ tools, and cards', text: 'Ask about the paper you were reading or the tabs you saved, and askcat uses bibcat’s, pdfcat’s, tabcat’s and your other apps’ tools. A change is shown first as a card, and done only when you allow it.' },
        ko: { title: '앱의 도구와 카드', text: '읽던 논문이나 저장한 탭에 대해 물어보면 askcat이 bibcat, pdfcat, tabcat 같은 앱의 도구를 써요. 바꾸는 일은 먼저 카드로 보여 주고, 허락할 때만 해요.' } },
      { picture: '/news/1.0.0-skills.webp', icon: BookOpenText,
        en: { title: 'Skills', text: 'Instructions for kinds of task, in the Agent Skills format: write your own or bring one from GitHub in Settings, and use those your apps come with. A skill can only narrow what a chat may do.' },
        ko: { title: '스킬', text: '어떤 일을 하는 방법을 Agent Skills 형식으로 적어 둔 거예요. 설정에서 직접 쓰거나 GitHub에서 가져오고, 앱에 들어 있는 스킬도 써요. 스킬은 대화가 할 수 있는 일을 좁힐 뿐이에요.' } },
      { picture: '/news/1.0.0-mcp.webp', icon: Plug,
        en: { title: 'MCP', text: 'Add outside MCP servers and turn them on in a chat. askcat-mcp gives Claude Code, Codex, OpenCode and other agents your apps’ tools, with a token whose scopes you choose.' },
        ko: { title: 'MCP', text: '바깥 MCP 서버를 추가해 대화에서 켜요. askcat-mcp로 Claude Code, Codex, OpenCode 같은 에이전트도 내 앱의 도구를 써요. 토큰이 할 수 있는 일은 내가 정해요.' } },
      { picture: '/news/1.0.0-terminal.webp', icon: SquareTerminal,
        en: { title: 'In the terminal', text: 'The askcat command signs you in and starts OpenCode on your askcat models, with your apps’ tools; askcat ask asks one question. Its sessions show here, to read.' },
        ko: { title: '터미널에서', text: 'askcat 명령은 로그인하고, 내 askcat 모델과 앱의 도구로 OpenCode를 열어요. askcat ask로 하나만 물을 수도 있어요. 터미널의 대화는 여기서 읽어요.' } },
      { picture: '/news/1.0.0-long.webp', icon: FileText,
        en: { title: 'Long documents', text: 'A paper attached to a chat stays readable the whole chat. One too long for your server’s model is read whole, in parts, with notes of each; a quiz of the whole paper is made part by part.' },
        ko: { title: '긴 문서', text: '대화에 첨부한 논문은 대화 내내 읽을 수 있어요. 서버 모델이 한 번에 못 읽는 긴 문서는 부분마다 메모하며 끝까지 읽고, 논문 전체의 퀴즈도 부분별로 만들어요.' } },
      { picture: '/news/1.0.0-security.webp', icon: ShieldCheck,
        en: { title: 'Only you approve', text: 'Only you, in a browser, approve what a chat would do. Agents’ tokens can ask, read and use the tools their scopes allow, but never approve, change a chat’s mode or manage your account.' },
        ko: { title: '허락은 나만', text: '대화가 하려는 일은 브라우저에서 나만 허락해요. 에이전트의 토큰은 정한 범위 안에서 묻고, 읽고, 도구를 쓸 수 있지만, 허락하거나 대화 모드를 바꾸거나 계정을 관리하지는 못해요.' } },
    ],
  },
]
