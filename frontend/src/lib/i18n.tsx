import { createContext, useContext, useState, type ReactNode } from 'react'

type Lang = 'en' | 'hi'

const HI: Record<string, string> = {
  Dashboard: 'डैशबोर्ड',
  'Live trains': 'लाइव ट्रेनें',
  Wagons: 'वैगन',
  'Smart seals': 'स्मार्ट सील',
  'Security map': 'सुरक्षा मानचित्र',
  Alerts: 'अलर्ट',
  Incidents: 'घटनाएँ',
  Analytics: 'विश्लेषण',
  Reports: 'रिपोर्ट',
  'Device health': 'डिवाइस स्वास्थ्य',
  'IoT simulator': 'IoT सिम्युलेटर',
  Users: 'उपयोगकर्ता',
  'Audit log': 'ऑडिट लॉग',
  Settings: 'सेटिंग्स',
  'Officer app': 'अधिकारी ऐप',
  'Sign out': 'साइन आउट',
  'Seal intact': 'सील सुरक्षित',
  'Tampering detected': 'छेड़छाड़ पाई गई',
  'Suspicious activity': 'संदिग्ध गतिविधि',
  'Low battery': 'बैटरी कम',
  'Device offline': 'डिवाइस ऑफ़लाइन',
  'Seal missing': 'सील गायब',
  'Authorized opening': 'अधिकृत खोलना',
  'No seal installed': 'सील नहीं लगी',
  'Installed (not armed)': 'लगी (सक्रिय नहीं)',
  'Open alerts': 'खुले अलर्ट',
  'Seals in service': 'सेवा में सील',
  'Running trains': 'चलती ट्रेनें',
  Acknowledge: 'स्वीकार करें',
  Train: 'ट्रेन',
  Wagon: 'वैगन',
  Seal: 'सील',
  Battery: 'बैटरी',
  Location: 'स्थान',
  Timeline: 'समयरेखा',
  Origin: 'प्रारंभ',
  Destination: 'गंतव्य',
  'Live security alerts': 'लाइव सुरक्षा अलर्ट',
  'Sign in': 'साइन इन करें',
  Simulated: 'सिम्युलेटेड',
}

const I18nCtx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (s: string) => string }>(null as never)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem('rr_lang') as Lang) || 'en')
  const setLang = (l: Lang) => {
    localStorage.setItem('rr_lang', l)
    document.documentElement.lang = l
    setLangState(l)
  }
  const t = (s: string) => (lang === 'hi' ? HI[s] ?? s : s)
  return <I18nCtx.Provider value={{ lang, setLang, t }}>{children}</I18nCtx.Provider>
}

export const useT = () => useContext(I18nCtx)
