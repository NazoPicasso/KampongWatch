// i18n.js — lightweight internationalisation for KampongWatch.
//
// A tiny module-level store (no provider needed): components subscribe with the
// `useT()` hook via useSyncExternalStore and re-render whenever the language
// changes. The chosen language is persisted to localStorage and reflected on
// <html lang> so the document's system language follows the user's choice.
//
// EN is the source of truth for keys. Missing keys in other languages fall back
// to the English string, so the app never shows a raw key. The non-English
// strings cover the high-visibility "chrome" (nav, settings, headings, key
// buttons); a fluent speaker should review before shipping.

import { useSyncExternalStore } from 'react';

export const LANGS = [
  { code: 'en', label: 'EN',   name: 'English',        htmlLang: 'en' },
  { code: 'zh', label: '中文', name: '中文',            htmlLang: 'zh' },
  { code: 'ms', label: 'BM',   name: 'Bahasa Melayu',  htmlLang: 'ms' },
  { code: 'ta', label: 'TA',   name: 'தமிழ்',           htmlLang: 'ta' },
];

const STORAGE_KEY = 'kw_lang';
const SUPPORTED = LANGS.map((l) => l.code);

// ── Translation tables ────────────────────────────────────────────────
// Keyed by a stable dotted id. English is the canonical set; other languages
// only need to override what they translate.
const STRINGS = {
  en: {
    // Building hover labels / mobile dock
    'nav.watchtower.title': 'The Watchtower',
    'nav.watchtower.desc': 'Check links & screenshots for scams',
    'nav.billboard.title': 'Community Board',
    'nav.billboard.desc': 'See & vote on trending scam reports',
    'nav.report.title': 'Report House',
    'nav.report.desc': 'Submit a brand-new scam sighting',
    'nav.learn.title': 'Learn Hut',
    'nav.learn.desc': 'Read up on common scam tactics',
    'nav.reports.title': 'My Logs',
    'nav.reports.desc': 'Your check & report history + karma',
    'nav.settings.title': 'Options',
    'nav.settings.desc': 'Notifications, language & preferences',
    'dock.watchtower': 'Check',
    'dock.billboard': 'Board',
    'dock.report': 'Report',
    'dock.learn': 'Learn',
    'dock.reports': 'Logs',
    'dock.settings': 'Options',

    // Watchtower
    'watchtower.heading': 'THE WATCHTOWER',
    'watchtower.subheading': 'WATCHMAN IS ON DUTY',
    'watchtower.tab.url': 'URL',
    'watchtower.tab.screenshot': 'SCREENSHOT',
    'watchtower.url.label': 'PASTE A SUSPICIOUS LINK',
    'watchtower.url.hint': 'Fetches the page and runs Veritas — extracts claims and checks them against official sources.',
    'watchtower.screenshot.label': 'UPLOAD A SCREENSHOT',
    'watchtower.screenshot.hint': 'Aegis OCR reads the screenshot, extracts the conversation, and classifies scam type via LLM.',
    'watchtower.btn.idle': 'RAISE THE ALARM',
    'watchtower.btn.looking': 'WATCHMAN IS LOOKING...',
    'watchtower.btn.aegis': 'AEGIS IS READING SCREENSHOT...',
    'watchtower.btn.veritas': 'VERITAS IS CHECKING...',

    // Settings
    'settings.title': 'ACCOUNT & SETTINGS',
    'settings.eyebrow': 'TEND YOUR KAMPONG',
    'settings.profileLink.title': 'VIEW MY PROFILE',
    'settings.profileLink.sub': 'Avatar, karma & your village tally',
    'settings.notifications': 'NOTIFICATIONS',
    'settings.language': 'LANGUAGE',
    'settings.language.selected': 'Selected:',
    'settings.kampongs': 'MY KAMPONGS',
    'settings.addKampong': '+ ADD KAMPONG',
    'settings.danger': 'DANGER ZONE',
    'settings.resetTour': 'RESET TUTORIAL TOUR',
    'settings.signOut': 'SIGN OUT',
    'settings.remove': 'REMOVE',
    'settings.tourReset': 'Tour will play again on next refresh',
    'settings.updated': 'SETTINGS UPDATED',
    'settings.langChanged': 'Language changed',
    'settings.subtitle.prefix': 'Signed in as',
    'settings.subtitle.suffix': '· Notifications, language, and the kampongs you watch over.',
    'settings.watchers': 'watchers',
    'settings.kampongAdded': '{name} added',
    'notify.spike.label': 'Push when a link I checked spikes',
    'notify.spike.desc': 'Get notified if a verdict changes from safe to suspicious.',
    'notify.match.label': 'Trending match in my kampong',
    'notify.match.desc': 'Daily alert if a scam I reported starts trending nearby.',
    'notify.digest.label': 'Daily kampong digest (email)',
    'notify.digest.desc': 'Top 5 scams in your village every morning at 8am.',
    'notify.weekly.label': 'Weekly karma summary',
    'notify.weekly.desc': 'Sunday recap of your karma earned and tier progress.',

    // Page titles
    'page.board.title': 'COMMUNITY BOARD',
    'page.report.title': 'REPORT A SCAM',
    'page.learn.title': 'THE LEARNING HUT',
    'page.learn.eyebrow': 'OPTIMUS IS TEACHING',
    'page.logs.title': 'MY VERIFIED LOGS',
    'page.logs.eyebrow': 'YOUR VILLAGE LEDGER',
    'page.profile.title': 'MY PROFILE',
  },

  zh: {
    'nav.watchtower.title': '瞭望塔',
    'nav.watchtower.desc': '检查链接和截图是否为诈骗',
    'nav.billboard.title': '社区公告板',
    'nav.billboard.desc': '查看并投票热门诈骗举报',
    'nav.report.title': '举报屋',
    'nav.report.desc': '提交全新的诈骗线索',
    'nav.learn.title': '学习小屋',
    'nav.learn.desc': '了解常见的诈骗手法',
    'nav.reports.title': '我的记录',
    'nav.reports.desc': '你的检查与举报历史及积分',
    'nav.settings.title': '设置',
    'nav.settings.desc': '通知、语言与偏好设置',
    'dock.watchtower': '检查',
    'dock.billboard': '公告板',
    'dock.report': '举报',
    'dock.learn': '学习',
    'dock.reports': '记录',
    'dock.settings': '设置',

    'watchtower.heading': '瞭望塔',
    'watchtower.subheading': '守望者正在值班',
    'watchtower.tab.url': '网址',
    'watchtower.tab.screenshot': '截图',
    'watchtower.url.label': '粘贴可疑链接',
    'watchtower.url.hint': '抓取页面并运行 Veritas——提取声明并对照官方来源核查。',
    'watchtower.screenshot.label': '上传截图',
    'watchtower.screenshot.hint': 'Aegis 的 OCR 读取截图、提取对话，并通过 LLM 分类诈骗类型。',
    'watchtower.btn.idle': '拉响警报',
    'watchtower.btn.looking': '守望者正在查看……',
    'watchtower.btn.aegis': 'AEGIS 正在读取截图……',
    'watchtower.btn.veritas': 'VERITAS 正在核查……',

    'settings.title': '账户与设置',
    'settings.eyebrow': '打理你的甘榜',
    'settings.profileLink.title': '查看我的个人资料',
    'settings.profileLink.sub': '头像、积分与你的村庄统计',
    'settings.notifications': '通知',
    'settings.language': '语言',
    'settings.language.selected': '已选择：',
    'settings.kampongs': '我的甘榜',
    'settings.addKampong': '+ 添加甘榜',
    'settings.danger': '危险区域',
    'settings.resetTour': '重置新手导览',
    'settings.signOut': '退出登录',
    'settings.remove': '移除',
    'settings.tourReset': '导览将在下次刷新时再次播放',
    'settings.updated': '设置已更新',
    'settings.langChanged': '语言已更改',
    'settings.subtitle.prefix': '登录为',
    'settings.subtitle.suffix': '· 通知、语言以及你守护的甘榜。',
    'settings.watchers': '位守望者',
    'settings.kampongAdded': '已添加 {name}',
    'notify.spike.label': '我检查过的链接出现激增时推送',
    'notify.spike.desc': '如果判定从安全变为可疑，将通知你。',
    'notify.match.label': '我的甘榜出现热门匹配',
    'notify.match.desc': '如果我举报的诈骗在附近开始流行，每日提醒。',
    'notify.digest.label': '每日甘榜摘要（电子邮件）',
    'notify.digest.desc': '每天早上 8 点推送你村庄的前 5 大诈骗。',
    'notify.weekly.label': '每周积分总结',
    'notify.weekly.desc': '周日回顾你获得的积分和等级进度。',

    'page.board.title': '社区公告板',
    'page.report.title': '举报诈骗',
    'page.learn.title': '学习小屋',
    'page.learn.eyebrow': 'OPTIMUS 正在教学',
    'page.logs.title': '我的核实记录',
    'page.logs.eyebrow': '你的村庄账本',
    'page.profile.title': '我的个人资料',
  },

  ms: {
    'nav.watchtower.title': 'Menara Pengawas',
    'nav.watchtower.desc': 'Periksa pautan & tangkap layar untuk penipuan',
    'nav.billboard.title': 'Papan Komuniti',
    'nav.billboard.desc': 'Lihat & undi laporan penipuan terkini',
    'nav.report.title': 'Rumah Laporan',
    'nav.report.desc': 'Hantar laporan penipuan baharu',
    'nav.learn.title': 'Pondok Belajar',
    'nav.learn.desc': 'Pelajari taktik penipuan biasa',
    'nav.reports.title': 'Log Saya',
    'nav.reports.desc': 'Sejarah semakan & laporan anda + karma',
    'nav.settings.title': 'Pilihan',
    'nav.settings.desc': 'Pemberitahuan, bahasa & keutamaan',
    'dock.watchtower': 'Periksa',
    'dock.billboard': 'Papan',
    'dock.report': 'Lapor',
    'dock.learn': 'Belajar',
    'dock.reports': 'Log',
    'dock.settings': 'Pilihan',

    'watchtower.heading': 'MENARA PENGAWAS',
    'watchtower.subheading': 'PENGAWAS SEDANG BERTUGAS',
    'watchtower.tab.url': 'URL',
    'watchtower.tab.screenshot': 'TANGKAP LAYAR',
    'watchtower.url.label': 'TAMPAL PAUTAN MENCURIGAKAN',
    'watchtower.url.hint': 'Mengambil halaman dan menjalankan Veritas — mengekstrak dakwaan dan menyemaknya terhadap sumber rasmi.',
    'watchtower.screenshot.label': 'MUAT NAIK TANGKAP LAYAR',
    'watchtower.screenshot.hint': 'OCR Aegis membaca tangkap layar, mengekstrak perbualan, dan mengelaskan jenis penipuan melalui LLM.',
    'watchtower.btn.idle': 'BUNYIKAN PENGGERA',
    'watchtower.btn.looking': 'PENGAWAS SEDANG MENELITI...',
    'watchtower.btn.aegis': 'AEGIS SEDANG MEMBACA TANGKAP LAYAR...',
    'watchtower.btn.veritas': 'VERITAS SEDANG MENYEMAK...',

    'settings.title': 'AKAUN & TETAPAN',
    'settings.eyebrow': 'JAGA KAMPUNG ANDA',
    'settings.profileLink.title': 'LIHAT PROFIL SAYA',
    'settings.profileLink.sub': 'Avatar, karma & jumlah kampung anda',
    'settings.notifications': 'PEMBERITAHUAN',
    'settings.language': 'BAHASA',
    'settings.language.selected': 'Dipilih:',
    'settings.kampongs': 'KAMPUNG SAYA',
    'settings.addKampong': '+ TAMBAH KAMPUNG',
    'settings.danger': 'ZON BAHAYA',
    'settings.resetTour': 'TETAP SEMULA LAWATAN TUTORIAL',
    'settings.signOut': 'LOG KELUAR',
    'settings.remove': 'BUANG',
    'settings.tourReset': 'Lawatan akan dimainkan semula pada muat semula berikutnya',
    'settings.updated': 'TETAPAN DIKEMAS KINI',
    'settings.langChanged': 'Bahasa ditukar',
    'settings.subtitle.prefix': 'Log masuk sebagai',
    'settings.subtitle.suffix': '· Pemberitahuan, bahasa, dan kampung yang anda awasi.',
    'settings.watchers': 'pengawas',
    'settings.kampongAdded': '{name} ditambah',
    'notify.spike.label': 'Tolak apabila pautan yang saya semak melonjak',
    'notify.spike.desc': 'Dapat pemberitahuan jika keputusan berubah daripada selamat kepada mencurigakan.',
    'notify.match.label': 'Padanan sohor kini di kampung saya',
    'notify.match.desc': 'Amaran harian jika penipuan yang saya laporkan mula popular berdekatan.',
    'notify.digest.label': 'Ringkasan harian kampung (e-mel)',
    'notify.digest.desc': '5 penipuan teratas di kampung anda setiap pagi jam 8.',
    'notify.weekly.label': 'Ringkasan karma mingguan',
    'notify.weekly.desc': 'Imbasan Ahad tentang karma yang anda peroleh dan kemajuan tahap.',

    'page.board.title': 'PAPAN KOMUNITI',
    'page.report.title': 'LAPOR PENIPUAN',
    'page.learn.title': 'PONDOK PEMBELAJARAN',
    'page.learn.eyebrow': 'OPTIMUS SEDANG MENGAJAR',
    'page.logs.title': 'LOG SAYA YANG DISAHKAN',
    'page.logs.eyebrow': 'LEJAR KAMPUNG ANDA',
    'page.profile.title': 'PROFIL SAYA',
  },

  ta: {
    'nav.watchtower.title': 'காவல் கோபுரம்',
    'nav.watchtower.desc': 'மோசடிக்காக இணைப்புகள் & திரைப்படங்களைச் சரிபார்க்கவும்',
    'nav.billboard.title': 'சமூகப் பலகை',
    'nav.billboard.desc': 'பிரபலமான மோசடி அறிக்கைகளைப் பார்த்து வாக்களியுங்கள்',
    'nav.report.title': 'புகார் இல்லம்',
    'nav.report.desc': 'புதிய மோசடியைப் புகாரளிக்கவும்',
    'nav.learn.title': 'கற்றல் குடில்',
    'nav.learn.desc': 'பொதுவான மோசடி உத்திகளைப் படியுங்கள்',
    'nav.reports.title': 'எனது பதிவுகள்',
    'nav.reports.desc': 'உங்கள் சோதனை & புகார் வரலாறு + கர்மா',
    'nav.settings.title': 'விருப்பங்கள்',
    'nav.settings.desc': 'அறிவிப்புகள், மொழி & விருப்பத்தேர்வுகள்',
    'dock.watchtower': 'சரிபார்',
    'dock.billboard': 'பலகை',
    'dock.report': 'புகார்',
    'dock.learn': 'கற்க',
    'dock.reports': 'பதிவுகள்',
    'dock.settings': 'விருப்பம்',

    'watchtower.heading': 'காவல் கோபுரம்',
    'watchtower.subheading': 'காவலர் பணியில் உள்ளார்',
    'watchtower.tab.url': 'URL',
    'watchtower.tab.screenshot': 'திரைப்படம்',
    'watchtower.url.label': 'சந்தேகத்திற்குரிய இணைப்பை ஒட்டவும்',
    'watchtower.url.hint': 'பக்கத்தைப் பெற்று Veritas-ஐ இயக்குகிறது — கூற்றுகளைப் பிரித்தெடுத்து அதிகாரப்பூர்வ ஆதாரங்களுடன் சரிபார்க்கிறது.',
    'watchtower.screenshot.label': 'திரைப்படத்தைப் பதிவேற்றவும்',
    'watchtower.screenshot.hint': 'Aegis OCR திரைப்படத்தைப் படித்து, உரையாடலைப் பிரித்தெடுத்து, LLM மூலம் மோசடி வகையை வகைப்படுத்துகிறது.',
    'watchtower.btn.idle': 'எச்சரிக்கையை எழுப்பு',
    'watchtower.btn.looking': 'காவலர் பார்க்கிறார்...',
    'watchtower.btn.aegis': 'AEGIS திரைப்படத்தைப் படிக்கிறது...',
    'watchtower.btn.veritas': 'VERITAS சரிபார்க்கிறது...',

    'settings.title': 'கணக்கு & அமைப்புகள்',
    'settings.eyebrow': 'உங்கள் கிராமத்தைப் பராமரியுங்கள்',
    'settings.profileLink.title': 'எனது சுயவிவரத்தைப் பார்க்கவும்',
    'settings.profileLink.sub': 'அவதாரம், கர்மா & உங்கள் கிராம எண்ணிக்கை',
    'settings.notifications': 'அறிவிப்புகள்',
    'settings.language': 'மொழி',
    'settings.language.selected': 'தேர்ந்தெடுக்கப்பட்டது:',
    'settings.kampongs': 'எனது கிராமங்கள்',
    'settings.addKampong': '+ கிராமத்தைச் சேர்',
    'settings.danger': 'ஆபத்து மண்டலம்',
    'settings.resetTour': 'பயிற்சி சுற்றுப்பயணத்தை மீட்டமை',
    'settings.signOut': 'வெளியேறு',
    'settings.remove': 'அகற்று',
    'settings.tourReset': 'அடுத்த முறை புதுப்பிக்கும்போது சுற்றுப்பயணம் மீண்டும் இயங்கும்',
    'settings.updated': 'அமைப்புகள் புதுப்பிக்கப்பட்டன',
    'settings.langChanged': 'மொழி மாற்றப்பட்டது',
    'settings.subtitle.prefix': 'உள்நுழைந்தவர்',
    'settings.subtitle.suffix': '· அறிவிப்புகள், மொழி, மற்றும் நீங்கள் கண்காணிக்கும் கிராமங்கள்.',
    'settings.watchers': 'கண்காணிப்பாளர்கள்',
    'settings.kampongAdded': '{name} சேர்க்கப்பட்டது',
    'notify.spike.label': 'நான் சரிபார்த்த இணைப்பு உயரும்போது அறிவி',
    'notify.spike.desc': 'தீர்ப்பு பாதுகாப்பானதிலிருந்து சந்தேகத்திற்குரியதாக மாறினால் அறிவிக்கப்படும்.',
    'notify.match.label': 'எனது கிராமத்தில் பிரபலமான பொருத்தம்',
    'notify.match.desc': 'நான் புகாரளித்த மோசடி அருகில் பிரபலமானால் தினசரி எச்சரிக்கை.',
    'notify.digest.label': 'தினசரி கிராம சுருக்கம் (மின்னஞ்சல்)',
    'notify.digest.desc': 'உங்கள் கிராமத்தின் முதல் 5 மோசடிகள் தினமும் காலை 8 மணிக்கு.',
    'notify.weekly.label': 'வாராந்திர கர்மா சுருக்கம்',
    'notify.weekly.desc': 'நீங்கள் பெற்ற கர்மா மற்றும் நிலை முன்னேற்றத்தின் ஞாயிறு மறுபார்வை.',

    'page.board.title': 'சமூகப் பலகை',
    'page.report.title': 'மோசடியைப் புகாரளி',
    'page.learn.title': 'கற்றல் குடில்',
    'page.learn.eyebrow': 'OPTIMUS கற்பிக்கிறது',
    'page.logs.title': 'எனது சரிபார்க்கப்பட்ட பதிவுகள்',
    'page.logs.eyebrow': 'உங்கள் கிராமப் பேரேடு',
    'page.profile.title': 'எனது சுயவிவரம்',
  },
};

// ── Store ──────────────────────────────────────────────────────────────
function readStored() {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    if (v && SUPPORTED.includes(v)) return v;
  } catch (_) { /* ignore */ }
  return 'en';
}

let currentLang = readStored();
const listeners = new Set();

function applyHtmlLang(code) {
  const entry = LANGS.find((l) => l.code === code);
  try {
    document.documentElement.lang = entry ? entry.htmlLang : 'en';
  } catch (_) { /* SSR / no document */ }
}

// Reflect the persisted choice on the document as soon as the module loads.
applyHtmlLang(currentLang);

export function getLang() {
  return currentLang;
}

export function setLang(code) {
  if (!SUPPORTED.includes(code) || code === currentLang) return;
  currentLang = code;
  try { localStorage.setItem(STORAGE_KEY, code); } catch (_) { /* ignore */ }
  applyHtmlLang(code);
  listeners.forEach((fn) => fn());
}

function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Core lookup: current language → English fallback → the key itself.
// Supports `{var}` interpolation via the optional `vars` object.
export function t(key, vars) {
  const table = STRINGS[currentLang] || STRINGS.en;
  let str = table[key];
  if (str == null) str = STRINGS.en[key];
  if (str == null) return key;
  if (vars) {
    str = str.replace(/\{(\w+)\}/g, (m, name) => (name in vars ? String(vars[name]) : m));
  }
  return str;
}

// Hook: subscribe a component to language changes and return a bound `t`.
export function useT() {
  const lang = useSyncExternalStore(subscribe, getLang, getLang);
  return { t, lang, setLang };
}
