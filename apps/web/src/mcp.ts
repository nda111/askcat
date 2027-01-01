// Outside MCP servers (the server's mcpout.py): the account's, their tools as listed when added, the official MCP Registry browsed. A
// server's headers (its key) are kept as a provider's key is (api.ts): sealed here with the vault for the account's other browsers, and
// sent once with this browser's own secret, so the server keeps them wrapped for this browser only.
import { openText } from '@corecat/client/vault'
import { askVault } from '@corecat/ui/components/vault-dialog'
import { useEffect, useSyncExternalStore } from 'react'
import { api, ApiError, seal, type Kept } from './api'

export type McpKind = 'read' | 'change' | 'lasting'
export type McpSends = { name: string; type: string; required: boolean; about: string }
export type McpTool = { name: string; title: string; description: string; kind: McpKind; hints: Record<string, boolean>; sends: McpSends[] }
/** A program's: a registry's package with its version pinned, run in askcat's sandbox (mcpbox.py); `command`: what it's run with */
export type McpStdio = { type: 'pypi' | 'npm'; package: string; version: string; command?: string }
/** As the server looked at it, before it's added (a program's: `stdio`, and whether the admin lets it reach the network) */
/** (a program's) what it installs: each package, its version and a hash (npm's sha512 of its file; a wheel's sha256 of its RECORD) */
export type McpResolved = { name: string; version: string; hash: string }
export type McpSeen = { url: string; host: string; title: string; version: string; about: string; tools: McpTool[]; stdio?: McpStdio; net?: boolean; resolved?: McpResolved[] }
export type McpServer = McpSeen & { id: number; name: string; found: string; heads: string[]; sealed: string | null; key_here: boolean; needs_key: boolean; reads: number; changes: boolean; looked_at: number }
export type RegistryHeader = { name: string; about: string; secret: boolean; required: boolean; value?: string }
export type RegistryRemote = { type: string; url: string; headers: RegistryHeader[]; ok: boolean; why?: 'sse' | 'template' | 'address' | 'other' }
/** A package of a server's that askcat could run in its sandbox; `env`: the variables it wants; `args`: it wants arguments askcat doesn't give */
export type RegistryProgram = McpStdio & { env: RegistryHeader[]; args: boolean }
export type RegistryServer = { name: string; title: string; description: string; version: string; website: string; repository: string; remotes: RegistryRemote[]; packages: number; programs?: RegistryProgram[]; status: string; suggested: string }

// (the account's, as the server says: read once, and again as they change here)
let servers: McpServer[] = [], on = true, programs = false, asked = 0
const heard = new Set<() => void>()
export async function refreshMcp() {
  asked = Date.now()
  try { const r = await api<{ on: boolean; stdio?: boolean; servers: McpServer[] }>('GET', '/mcp'); servers = r.servers; on = r.on; programs = !!r.stdio } catch { return }
  heard.forEach((f) => f())
}
const snapshot = () => servers
export function useMcpServers(): McpServer[] {
  useEffect(() => { if (!asked) void refreshMcp() }, [])
  return useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, snapshot)
}
export const mcpOn = () => on
/** Whether the admin lets accounts add programs (run in the sandbox) */
export const mcpPrograms = () => programs

/** Looked at before it's added: at its address, or (`stdio`) a program, installed in the sandbox and started once; `headers`: then its environment */
export const lookMcp = (url: string, headers: Record<string, string>, stdio?: McpStdio) => api<McpSeen>('POST', '/mcp/look', stdio ? { stdio, headers } : { url, headers })
/** Added, its headers sealed with the vault (asked for, if it has any). null: the vault wasn't opened */
export async function addMcp(p: { url: string; name: string; headers: Record<string, string>; found?: string; stdio?: McpStdio }): Promise<McpServer | null> {
  const has = Object.keys(p.headers).length > 0
  const sealed = has ? await seal(JSON.stringify(p.headers)) : null
  if (has && !sealed) return null
  const made = await api<McpServer>('POST', '/mcp', { ...p, ...(sealed && { sealed }) })
  void refreshMcp()
  return made
}
/** Its headers opened from the vault here, and kept for this browser. false: the vault wasn't opened */
export async function openMcpHere(s: McpServer): Promise<boolean> {
  if (!s.sealed) throw new ApiError(400, 'no key kept')
  const vault = await askVault()
  if (!vault) return false
  const kept = JSON.parse(s.sealed) as Kept
  const headers = JSON.parse(await openText(vault, { iv: kept.iv, data: kept.data }, kept.about)) as Record<string, string>
  await api('PUT', `/mcp/${s.id}/key`, { headers })
  void refreshMcp()
  return true
}
export const lookMcpAgain = (id: number) => api<McpServer>('POST', `/mcp/${id}/look`).finally(refreshMcp)
export const removeMcp = (id: number) => api('DELETE', `/mcp/${id}`).finally(refreshMcp)
export const findMcp = (search: string, cursor = '') =>
  api<{ servers: RegistryServer[]; next: string | null }>('GET', `/mcp/registry?${new URLSearchParams({ ...(search && { search }), ...(cursor && { cursor }) })}`)
