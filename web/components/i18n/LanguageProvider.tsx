'use client'

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from 'react'

export type Language = 'th' | 'en'

export type LocalizedValue<T = string> = Record<Language, T>

export const DEFAULT_LANGUAGE: Language = 'th'
export const LANGUAGE_STORAGE_KEY = 'thaiball-language'

type LanguageContextValue = {
  language: Language
  setLanguage: (language: Language) => void
  toggleLanguage: () => void
  translate: <T>(values: LocalizedValue<T>) => T
}

const LanguageContext = createContext<LanguageContextValue | null>(null)

function isLanguage(value: string | null): value is Language {
  return value === 'th' || value === 'en'
}

type LanguageProviderProps = {
  children: ReactNode
  defaultLanguage?: Language
}

export function LanguageProvider({
  children,
  defaultLanguage = DEFAULT_LANGUAGE,
}: LanguageProviderProps) {
  const fallbackLanguage = useRef<Language>(defaultLanguage)
  const hasInMemoryOverride = useRef(false)
  const listeners = useRef(new Set<() => void>())

  const subscribe = useCallback((onStoreChange: () => void) => {
    listeners.current.add(onStoreChange)

    const handleStorage = (event: StorageEvent) => {
      if (event.key !== LANGUAGE_STORAGE_KEY) return

      fallbackLanguage.current = isLanguage(event.newValue)
        ? event.newValue
        : defaultLanguage
      hasInMemoryOverride.current = true
      onStoreChange()
    }

    window.addEventListener('storage', handleStorage)

    return () => {
      listeners.current.delete(onStoreChange)
      window.removeEventListener('storage', handleStorage)
    }
  }, [defaultLanguage])

  const getSnapshot = useCallback((): Language => {
    if (hasInMemoryOverride.current) return fallbackLanguage.current

    try {
      const savedLanguage = window.localStorage.getItem(LANGUAGE_STORAGE_KEY)
      if (isLanguage(savedLanguage)) return savedLanguage
    } catch {
      // Storage can be unavailable in private or restricted browser contexts.
    }

    return fallbackLanguage.current
  }, [])

  // React uses this snapshot for SSR and the hydration pass, so the first
  // client markup always matches the server before restoring localStorage.
  const getServerSnapshot = useCallback(
    () => defaultLanguage,
    [defaultLanguage],
  )

  const language = useSyncExternalStore(
    subscribe,
    getSnapshot,
    getServerSnapshot,
  )

  const setLanguage = useCallback(
    (nextLanguage: Language) => {
      fallbackLanguage.current = nextLanguage
      hasInMemoryOverride.current = true

      try {
        window.localStorage.setItem(LANGUAGE_STORAGE_KEY, nextLanguage)
      } catch {
        // The in-memory fallback still allows switching for this browser tab.
      }
      document.cookie = `${LANGUAGE_STORAGE_KEY}=${nextLanguage}; Path=/; Max-Age=31536000; SameSite=Lax`

      document.documentElement.lang = nextLanguage
      listeners.current.forEach((listener) => listener())
    },
    [],
  )

  useEffect(() => {
    document.documentElement.lang = language
    document.cookie = `${LANGUAGE_STORAGE_KEY}=${language}; Path=/; Max-Age=31536000; SameSite=Lax`
  }, [language])

  const toggleLanguage = useCallback(() => {
    setLanguage(language === 'th' ? 'en' : 'th')
  }, [language, setLanguage])

  const translate = useCallback(
    <T,>(values: LocalizedValue<T>) => values[language],
    [language],
  )

  const value = useMemo(
    () => ({
      language,
      setLanguage,
      toggleLanguage,
      translate,
    }),
    [language, setLanguage, toggleLanguage, translate],
  )

  return (
    <LanguageContext.Provider value={value}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage() {
  const context = useContext(LanguageContext)

  if (!context) {
    throw new Error('useLanguage must be used within a LanguageProvider')
  }

  return context
}
