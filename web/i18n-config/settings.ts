import type { InitOptions } from 'i18next'
import { namespaces } from './resources'

export function getInitOptions(): InitOptions {
  return {
    // EVE Battery: fall back to zh-Hans when key is missing
    load: 'currentOnly',
    fallbackLng: 'zh-Hans',
    partialBundledLanguages: true,
    keySeparator: false,
    ns: namespaces,
    interpolation: {
      escapeValue: false,
    },
  }
}
