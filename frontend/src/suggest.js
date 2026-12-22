// The suggested next message in the chat box: Tab puts it in the box, Enter sends it. It comes from
// rules over what the page already knows (the yes/no question, the tools the last reply used, the
// saved checklist), so it costs nothing and never calls the model.
import { parseQuestion } from "./components/ConfirmCard.jsx";
import { nextStep, plainName } from "./plan.js";

const SAY = {
  english: {
    yes: "Yes",
    save: "Please save this as my checklist.",
    how: (step) => `How do I get ${step}, and how much does it cost?`,
    remind: (step) => `Remind me about ${step} next Friday.`,
    finished: (step) => `I have finished ${step}.`,
  },
  pidgin: {
    yes: "Yes, do am",
    save: "Abeg save am as my checklist.",
    how: (step) => `How I go take do ${step}, and how much e cost?`,
    remind: (step) => `Abeg remind me about ${step} next Friday.`,
    finished: (step) => `I don finish ${step}.`,
  },
};
const ASKED_HOW = /^How (do I get|I go take do) /;
// words that only Pidgin uses, to follow the user's language when the switch is on Auto
const PIDGIN_WORDS = /\b(abeg|wetin|una|wahala|sabi|oya|dey|I don(?!['’t])|make I|e go)\b/i;

// messages: the conversation; pending: the yes/no question waiting for an answer; steps: the saved
// checklist's steps (null if none is saved); hasPlan: a plan was shown in this conversation;
// first: the suggestion for an empty conversation. Returns the suggestion, or null for none.
export function suggestReply({ messages, pending, steps, hasPlan, language, first }) {
  if (pending) return parseQuestion(pending).pidgin ? SAY.pidgin.yes : SAY.english.yes;
  const lastUser = [...messages].reverse().find((m) => m.from === "user");
  const pidgin = language === "pidgin" || (language === "auto" && PIDGIN_WORDS.test(lastUser?.text || ""));
  const say = pidgin ? SAY.pidgin : SAY.english;
  const next = steps && nextStep(steps);
  const step = next && plainName(next.name);
  if (!messages.length) return step ? say.how(step) : first;

  const last = messages[messages.length - 1];
  if (last.from !== "agent" || !last.final || last.error) return null;
  const did = (tool, status) => (last.final.tools || []).some((t) => t.tool === tool && t.status === status);
  let idea = null;
  if (step && did("set_reminder", "reminder_set")) idea = say.finished(step);
  else if (step && (did("save_checklist", "saved") || did("update_progress", "updated"))) idea = say.how(step);
  else if (step && ASKED_HOW.test(lastUser?.text || "")) idea = say.remind(step);
  else if (step) idea = say.how(step);
  else if (!steps && hasPlan && !did("save_checklist", "not_confirmed")) idea = say.save;
  return idea && idea !== lastUser?.text ? idea : null;
}
