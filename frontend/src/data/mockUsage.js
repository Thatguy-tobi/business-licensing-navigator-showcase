// Sample usage report for the admin page, in exactly the shape GET /admin/usage returns.
// The page shows it until it can reach the back end. The sizes are close to real Haiku runs:
// about 16,000 tokens in and 1,100 out per message (the system prompt and tool results are most of the input).

const HAIKU = "us.anthropic.claude-haiku-5-5 via Amazon Bedrock";
const SONNET = "us.anthropic.claude-sonnet-5-5 via Amazon Bedrock";

// messages per day, oldest first (30 days, ending today)
const MESSAGES = [0, 0, 3, 5, 2, 0, 8, 12, 6, 4, 0, 0, 15, 9, 22, 18, 7, 3, 0, 11, 26, 14, 9, 31, 12, 4, 0, 17, 21, 8];

// share of tool calls per message, from the evaluation runs
const TOOL_RATES = [
  ["plan_steps", 0.62, 0], ["vector_search", 0.55, 0.02], ["get_requirements", 0.31, 0], ["explain_path", 0.14, 0],
  ["save_checklist", 0.09, 0], ["get_dependencies", 0.08, 0], ["get_checklist", 0.07, 0], ["update_progress", 0.05, 0],
  ["set_reminder", 0.03, 0], ["handoff_to_human", 0.02, 0],
];

const wobble = (i, spread) => 1 + spread * Math.sin(i * 2.7 + 0.6);   // fixed, so the sample never changes on reload
const iso = (date) => date.toISOString().slice(0, 10);

export function sampleUsage(days, today = new Date()) {
  const counts = MESSAGES.slice(-days);
  while (counts.length < days) counts.unshift(0);
  const by_day = counts.map((messages, i) => {
    const date = new Date(today);
    date.setUTCDate(date.getUTCDate() - (days - 1 - i));
    return {
      date: iso(date), messages,
      input_tokens: Math.round(messages * 16200 * wobble(i, 0.12)),
      output_tokens: Math.round(messages * 1100 * wobble(i + 3, 0.2)),
    };
  });
  const messages = counts.reduce((a, b) => a + b, 0);
  const input_tokens = by_day.reduce((a, d) => a + d.input_tokens, 0);
  const output_tokens = by_day.reduce((a, d) => a + d.output_tokens, 0);
  const tools = TOOL_RATES.map(([tool, rate, failRate]) => ({
    tool, calls: Math.round(messages * rate), errors: Math.round(messages * failRate),
  })).filter((t) => t.calls > 0);
  const sonnetShare = messages ? 0.06 : 0;   // a few baseline-judge runs on Sonnet
  const recentTimes = by_day.filter((d) => d.messages).slice(-3).reverse();

  return {
    days, start: by_day[0].date, end: by_day[by_day.length - 1].date,
    totals: {
      messages, conversations: Math.round(messages / 4.2), users: Math.min(6, Math.ceil(messages / 25)),
      input_tokens, output_tokens, model_calls: Math.round(messages * 3.1),
      tool_calls: tools.reduce((a, t) => a + t.calls, 0), tool_errors: tools.reduce((a, t) => a + t.errors, 0),
      errors: messages > 40 ? 2 : 0, average_seconds: messages ? 11.8 : 0,
    },
    estimated_cost_usd: null,
    by_day,
    by_model: messages ? [
      { model: HAIKU, messages: Math.round(messages * (1 - sonnetShare)),
        input_tokens: Math.round(input_tokens * (1 - sonnetShare)), output_tokens: Math.round(output_tokens * (1 - sonnetShare)) },
      { model: SONNET, messages: Math.round(messages * sonnetShare),
        input_tokens: Math.round(input_tokens * sonnetShare), output_tokens: Math.round(output_tokens * sonnetShare) },
    ] : [],
    tools,
    recent: recentTimes.flatMap((d, n) => [
      { time: `${d.date}T16:42:10+00:00`, user: "demo-amaka", session: `demo-amaka-${n}a`, model: HAIKU,
        input_tokens: 16598, output_tokens: 1115, seconds: 13.5, tools: ["plan_steps", "get_requirements"], stop_reason: "end_turn" },
      { time: `${d.date}T14:05:31+00:00`, user: "test-ui", session: `test-ui-${n}b`, model: HAIKU,
        input_tokens: 10302, output_tokens: 968, seconds: 9.6, tools: ["save_checklist"], stop_reason: "end_turn" },
      { time: `${d.date}T14:05:02+00:00`, user: "test-ui", session: `test-ui-${n}b`, model: HAIKU,
        input_tokens: 5006, output_tokens: 481, seconds: 7.5, tools: ["plan_steps"], stop_reason: "interrupt" },
    ]).slice(0, 8),
  };
}
