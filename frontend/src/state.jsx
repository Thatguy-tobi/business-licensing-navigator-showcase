// What every page shares: who the (synthetic) user is, the reply language they picked, light or dark,
// and their conversation, kept in this browser (localStorage) so a reload does not lose the chat.
// A browser keeps one copy per address, so a new browser, a private window or another address
// (127.0.0.1 instead of localhost) has none: then the user's latest conversation comes from the server,
// which keeps every turn (src/logic/transcripts.py). Chats from the terminal come back the same way.
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { getConversation } from "./api.js";

const AppContext = createContext(null);
const USER_KEY = "navigator-user";
const LANGUAGE_KEY = "navigator-language";
const THEME_KEY = "navigator-theme";   // also read by the script in index.html, before the page draws
const THEMES = ["light", "dark"];
export const DEFAULT_USER = "demo-amaka";
export const LANGUAGES = [["auto", "Auto"], ["english", "English"], ["pidgin", "Pidgin"]];

// the same rule as the server's check_id: 1 to 64 characters, nothing a file name cannot hold
export const validUserId = (value) => /^[^\\/:*?"<>|\u0000-\u001f]{1,64}$/.test(value) && value.trim() === value && value.length > 0;

function read(key, fallback) {
  try {
    const value = localStorage.getItem(key);
    return value === null ? fallback : JSON.parse(value);
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window: not remembered */ }
}

const chatKey = (userId) => `navigator-chat-${userId}`;
const EMPTY_CHAT = { threadId: null, messages: [] };

// The chat saved in this browser for a user, or null. When the page has just opened, a reply still marked
// as arriving was cut off by a reload, so it is left out; when switching users it may really be arriving.
function savedChat(userId, { pageOpened = false } = {}) {
  const saved = read(chatKey(userId), null);
  if (!saved || !Array.isArray(saved.messages)) return null;
  return pageOpened ? { ...saved, messages: saved.messages.filter((m) => !m.streaming) } : saved;
}

// Light or dark: the user's pick once they make one, else the device setting. ?theme=dark or
// ?theme=light in the address picks one for that visit only (handy for testing).
function useTheme() {
  const [choice, setChoice] = useState(() => {
    const forced = new URLSearchParams(window.location.search).get("theme");
    const saved = THEMES.includes(forced) ? forced : read(THEME_KEY, null);
    return THEMES.includes(saved) ? saved : null;
  });
  const [deviceDark, setDeviceDark] = useState(() => window.matchMedia("(prefers-color-scheme: dark)").matches);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const change = () => setDeviceDark(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  const theme = choice || (deviceDark ? "dark" : "light");
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  const setTheme = useCallback((value) => { write(THEME_KEY, value); setChoice(value); }, []);
  return [theme, setTheme];
}

export function AppProvider({ children }) {
  const [theme, setTheme] = useTheme();
  const [userId, setUserIdState] = useState(() => {
    const saved = read(USER_KEY, DEFAULT_USER);
    return validUserId(saved) ? saved : DEFAULT_USER;
  });
  const [language, setLanguageState] = useState(() => {
    const saved = read(LANGUAGE_KEY, "auto");
    return LANGUAGES.some(([key]) => key === saved) ? saved : "auto";
  });
  // `owner` says whose conversation is on screen; it is never stored
  const [chat, setChatState] = useState(() => ({ ...(savedChat(userId, { pageOpened: true }) || EMPTY_CHAT), owner: userId }));

  useEffect(() => {
    const saved = savedChat(userId);
    setChatState((current) => (current.owner === userId ? current : { ...(saved || EMPTY_CHAT), owner: userId }));
    if (saved) return undefined;
    let wanted = true;
    getConversation(userId).then((found) => {
      if (!wanted || !found.threadId) return;
      setChatState((current) => {
        if (current.owner !== userId || current.messages.length) return current;   // switched again, or typing
        const restored = { threadId: found.threadId, messages: found.messages };
        write(chatKey(userId), restored);
        return { ...restored, owner: userId };
      });
    }).catch(() => { /* the server is not answering: start with an empty chat, as before */ });
    return () => { wanted = false; };
  }, [userId]);

  const setUserId = useCallback((value) => {
    if (!validUserId(value)) return false;
    write(USER_KEY, value);
    setUserIdState(value);
    return true;
  }, []);
  const setLanguage = useCallback((value) => { write(LANGUAGE_KEY, value); setLanguageState(value); }, []);
  // Update the chat with a function of the previous one. A reply that is still arriving after the user
  // switched belongs to the user who asked: it goes into their saved chat, not onto the new user's screen.
  const setChat = useCallback((update) => {
    const owner = userId;
    setChatState((previous) => {
      const onScreen = previous.owner === owner;
      const base = onScreen ? previous : (savedChat(owner) || EMPTY_CHAT);
      const next = typeof update === "function" ? update(base) : update;
      write(chatKey(owner), { threadId: next.threadId, messages: next.messages });
      return onScreen ? { ...next, owner } : previous;
    });
  }, [userId]);
  const newChat = useCallback(() => setChat(EMPTY_CHAT), [setChat]);

  const value = useMemo(() => ({ userId, setUserId, language, setLanguage, theme, setTheme, chat, setChat, newChat }),
    [userId, setUserId, language, setLanguage, theme, setTheme, chat, setChat, newChat]);
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export const useApp = () => useContext(AppContext);
