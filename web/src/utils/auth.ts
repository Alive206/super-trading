export const UNAUTHORIZED_EVENT = 'st:unauthorized'

const TOKEN_KEY = 'st_token'
const USERNAME_KEY = 'st_username'

export function getAuthToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function saveAuthSession(token: string, username: string): void {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USERNAME_KEY, username)
}

export function clearAuthSession(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USERNAME_KEY)
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
}
