// Helpers for the saved checklist and its reminders, shared by the pages.

// "Tax ID (national Tax ID and Lagos taxpayer ID)" -> "Tax ID"; "A OR B" -> "A"
export const plainName = (name) => name.split(" OR ")[0].replace(/\s*\([^)]*\)\s*$/, "");

// the step to do next: the first ready step, else the first whose order the sources do not state
export const nextStep = (steps) =>
  steps.find((s) => s.status === "ready" && !s.recurring) || steps.find((s) => s.status === "order_not_stated" && !s.recurring);

// a reminder's date at local midnight (remind_on is "YYYY-MM-DD")
export const reminderDate = (reminder) => new Date(`${reminder.remind_on}T00:00:00`);

export function startOfToday() {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

// today's and later reminders, soonest first; earlier ones, latest first
export function splitReminders(reminders) {
  const today = startOfToday();
  const sorted = [...reminders].sort((a, b) => a.remind_on.localeCompare(b.remind_on));
  return { upcoming: sorted.filter((r) => reminderDate(r) >= today), past: sorted.filter((r) => reminderDate(r) < today).reverse() };
}
