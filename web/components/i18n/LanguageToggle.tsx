'use client'

import { cn } from '@/lib/utils'
import { useLanguage, type Language } from './LanguageProvider'

const languages: Array<{ code: Language; shortLabel: string; name: string }> = [
  { code: 'th', shortLabel: 'TH', name: 'ภาษาไทย' },
  { code: 'en', shortLabel: 'EN', name: 'English' },
]

type LanguageToggleProps = {
  className?: string
}

export function LanguageToggle({ className }: LanguageToggleProps) {
  const { language, setLanguage } = useLanguage()

  return (
    <div
      className={cn(
        'inline-flex h-8 items-center rounded-lg border border-[var(--card-border)] bg-[var(--background)] p-0.5',
        className,
      )}
      role="group"
      aria-label={language === 'th' ? 'เลือกภาษา' : 'Choose language'}
    >
      {languages.map(({ code, shortLabel, name }) => {
        const isActive = language === code

        return (
          <button
            key={code}
            type="button"
            className={cn(
              'h-6 min-w-8 rounded-md px-1.5 text-[11px] font-semibold transition-colors',
              isActive
                ? 'bg-[var(--primary)] text-[var(--primary-foreground)]'
                : 'text-[var(--muted-foreground)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]',
            )}
            aria-pressed={isActive}
            aria-label={name}
            title={name}
            lang={code}
            onClick={() => setLanguage(code)}
          >
            {shortLabel}
          </button>
        )
      })}
    </div>
  )
}
