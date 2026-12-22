// Placeholder data, copied from the mockups. Every value here will later come from the FastAPI
// backend (lesson 2 onward); keeping it in one file shows exactly what the API must return.

export const ZOBO_STEPS = [
  { id: "cac", name: "CAC business name registration", reg: "CAC", status: "ready" },
  { id: "tax", name: "National Tax ID", reg: "NRS and JRB", status: "blocked", wait: "Waiting for CAC registration" },
  { id: "insp", name: "NAFDAC production facility inspection", reg: "NAFDAC", status: "blocked", wait: "Waiting for the Tax ID" },
  { id: "prem", name: "Lagos business premises registration", reg: "LIRS", status: "unstated" },
  { id: "prod", name: "NAFDAC product registration", reg: "NAFDAC", status: "blocked", wait: "Waiting for the inspection" },
  { id: "renew", name: "Lagos business premises renewal", reg: "LIRS", status: "yearly" },
];

// One conversation in each language. A message is either from the user or the agent; agent
// messages can carry an ordered list of steps (with citations), a note, and a pending confirmation.
export const CONVERSATIONS = {
  english: [
    { from: "user", text: "I want to start selling packaged zobo in Lagos. What do I need, and in what order?" },
    { from: "agent", text: "Two quick questions so I give you the right list. Will you register as a business name or a company? And will you keep customers' personal details?" },
    { from: "user", text: "Business name. No customer records, I sell at markets." },
    {
      from: "agent",
      text: "Here is your order for packaged zobo in Lagos. Each step needs the one before it.",
      steps: [
        { n: "1", name: "CAC business name registration", why: "Check the name, fill in the CAC-BNol form and pay the filing fee.", cites: ["CAC summary, S1"] },
        { n: "2", name: "National Tax ID", why: "Retrieved with your CAC registration number. It comes from your CAC records.", cites: ["Tax ID summary, S10", "S11"] },
        { n: "3", name: "NAFDAC production facility inspection", why: "The NAFDAC portal asks you to validate your Tax ID before it saves the application.", cites: ["NAFDAC summary, S4 p.2"] },
        { n: "4", name: "NAFDAC product registration", why: "Samples go for lab analysis after a satisfactory inspection.", cites: ["NAFDAC summary, S4 p.3, 5.1"] },
        { n: "?", muted: true, name: "Lagos business premises registration", why: "Up to ₦10,000 in urban areas. The sources do not say what must come first, so ask LIRS.", cites: ["Lagos premises summary, S9"] },
      ],
      note: { text: "NAFDAC lists drinks as high-risk products. Confirm which route applies to zobo before you apply.", cite: "S4 p.2, 1.5" },
      confirm: true,
    },
  ],
  pidgin: [
    { from: "user", text: "Abeg, I don finish my CAC registration. Wetin remain?" },
    {
      from: "agent",
      paragraphs: [
        { text: "Well done! Na your Tax ID be the next step. You go collect am for taxid.nrs.gov.ng with your CAC registration number.", cite: "Tax ID summary, S11" },
        { text: "After dat, NAFDAC go inspect your production room. Their portal go check your Tax ID first.", cite: "NAFDAC summary, S4 p.2" },
      ],
      confirmProgress: "CAC business name registration",
    },
  ],
};
