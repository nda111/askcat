// The words of OpenCode's sessions in the chat list ("In the terminal": Terminal.tsx, terminal.ts). Spread into i18n.ts's two languages
export const terminalText = {
  en: {
    inTerminal: 'In the terminal',
    terminalUntitled: 'Untitled session',
    terminalFrom: 'OpenCode, in the folder {folder} · {when}',
    terminalFromNoFolder: 'OpenCode · {when}',
    terminalReadOnly: 'A read-only copy: askcat in the terminal sends it after OpenCode runs. The session itself is on that computer.',
    terminalCut: 'The first {n} turns weren’t sent.',
    terminalContinue: 'Continue in the terminal:',
    terminalDeleteTitle: 'Delete askcat’s copy of “{name}”?',
    terminalDeleteText: 'Only the copy here goes: the session stays in OpenCode, and is sent again if it changes there.',
    terminalDeleted: 'Deleted.',
    terminalGone: 'This session isn’t here any more.',
  },
  ko: {
    inTerminal: '터미널에서',
    terminalUntitled: '제목 없는 세션',
    terminalFrom: 'OpenCode, {folder} 폴더 · {when}',
    terminalFromNoFolder: 'OpenCode · {when}',
    terminalReadOnly: '읽기 전용 사본이에요. 터미널의 askcat이 OpenCode를 실행한 뒤 보내요. 세션 자체는 그 컴퓨터에 있어요.',
    terminalCut: '처음 {n}개 턴은 보내지 않았어요.',
    terminalContinue: '터미널에서 이어 하기:',
    terminalDeleteTitle: '“{name}”의 askcat 사본을 삭제할까요?',
    terminalDeleteText: '여기 있는 사본만 삭제돼요. 세션은 OpenCode에 남고, 거기서 바뀌면 다시 보내져요.',
    terminalDeleted: '삭제했어요.',
    terminalGone: '이 세션은 더 이상 여기 없어요.',
  },
}
