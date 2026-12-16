const QUIZ_CATEGORY = "Varicose Veins";
const QUIZ_RECIPIENT = "support@bng.thinkowl.com";
const QUIZ_ANSWERS = [
  {
    correct: "D",
    options: { A: "VenaSeal glue", B: "Laser treatment", C: "Radiofrequency ablation", D: "Stripping and ligation" },
    explanation: "Stripping and ligation is a traditional surgical method that removes or ties off affected veins.",
  },
  {
    correct: "C",
    options: { A: "Laser treatment", B: "Radiofrequency ablation", C: "VenaSeal glue", D: "Stripping and ligation" },
    explanation: "VenaSeal uses a medical adhesive to close the vein rather than heat-based energy.",
  },
  {
    correct: "B",
    options: { A: "Yes", B: "No" },
    explanation: "No. Varicose veins can be associated with symptoms and underlying venous disease, so medical evaluation may be appropriate.",
  },
  {
    correct: "A",
    options: { A: "Yes", B: "No" },
    explanation: "Yes. Persistent leg pain should be assessed by a qualified clinician even when enlarged veins are not visible.",
  },
  {
    correct: "D",
    options: { A: "Increasing age only", B: "Previous leg injury only", C: "Neither age nor previous leg injury", D: "Both age and previous leg injury" },
    explanation: "Both increasing age and previous leg injury may contribute to the risk of developing varicose veins.",
  },
];

const WINDOW_MS = 60_000;
const MAX_PER_WINDOW = 5;
const hits = new Map();
const claimedSubmissions = new Map();

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

function rateLimited(ip) {
  const now = Date.now();
  const recent = (hits.get(ip) || []).filter((time) => now - time < WINDOW_MS);
  recent.push(now);
  hits.set(ip, recent);
  if (hits.size > 5000) hits.clear();
  return recent.length > MAX_PER_WINDOW;
}

function clean(value, maxLength) {
  return String(value ?? "").trim().slice(0, maxLength);
}

function validParticipantName(name) {
  return name.length >= 2 && name.length <= 120;
}

function validRegistrationId(identifier) {
  return /^[A-Za-z0-9+][A-Za-z0-9 ._\/+()#-]{1,39}$/.test(identifier);
}

async function quizIsActive(request, env) {
  if (!env.ASSETS) return false;
  const assetUrl = new URL("/data/bng-con-2026-quiz.json", request.url);
  const response = await env.ASSETS.fetch(new Request(assetUrl, { headers: { Accept: "application/json" } }));
  if (!response.ok) return false;
  const config = await response.json();
  return config && config.isActive === true;
}

function buildReview(answers) {
  return QUIZ_ANSWERS.map((item, index) => ({
    questionNumber: index + 1,
    selectedOption: answers[index],
    correctOption: item.correct,
    correct: answers[index] === item.correct,
    explanation: item.explanation,
  }));
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[character]));
}

function answerLabel(questionIndex, answer) {
  const item = QUIZ_ANSWERS[questionIndex];
  return `${answer}. ${item.options[answer] || "Unknown answer"}`;
}

function submittedAtIst() {
  return `${new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(new Date())} IST`;
}

function quizEmailRows(data) {
  return [
    ["Source", "BnG Con 2026 – Quiz"],
    ["Participant Name", data.name],
    ["Registration ID or Mobile Number", data.registrationId || "Not provided"],
    ["Quiz Category", QUIZ_CATEGORY],
    ...data.answers.map((answer, index) => [`Question ${index + 1} Selected Answer`, answerLabel(index, answer)]),
    ["Total Correct Answers", String(data.score)],
    ["Total Incorrect Answers", String(QUIZ_ANSWERS.length - data.score)],
    ["Final Score", `${data.score}/${QUIZ_ANSWERS.length}`],
    ["Percentage", `${Math.round((data.score / QUIZ_ANSWERS.length) * 100)}%`],
    ["Submission Date and Time (IST)", data.submittedAt],
    ["Unique Submission ID", data.submissionId],
  ];
}

function renderQuizEmail(data) {
  const rows = quizEmailRows(data);
  const htmlRows = rows.map(([label, value]) => `
    <tr>
      <td style="padding:10px 12px;border-bottom:1px solid #e6edf0;color:#58717d;font:600 12px/18px Arial,sans-serif;vertical-align:top;width:220px">${escapeHtml(label)}</td>
      <td style="padding:10px 12px;border-bottom:1px solid #e6edf0;color:#152b36;font:400 14px/21px Arial,sans-serif;word-break:break-word">${escapeHtml(value)}</td>
    </tr>`).join("");
  return {
    html: `<!doctype html><html><body style="margin:0;padding:24px;background:#f2f7f8"><div style="max-width:700px;margin:0 auto;background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 4px 24px rgba(15,49,63,.10)"><div style="padding:24px 28px;background:#24586b;color:#fff"><div style="font:700 13px/18px Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#bde4e3">Bankers Vascular Centre</div><h1 style="margin:8px 0 0;font:700 24px/32px Arial,sans-serif">BnG Con 2026 – Quiz Response</h1></div><div style="padding:24px 28px 28px"><table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border:1px solid #e6edf0;border-radius:10px;border-spacing:0;overflow:hidden">${htmlRows}</table></div></div></body></html>`,
    text: rows.map(([label, value]) => `${label}: ${value}`).join("\n"),
  };
}

async function sendQuizEmail(env, data) {
  if (!env.RESEND_API_KEY) throw new Error("Resend is not configured");
  const email = renderQuizEmail(data);
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from: env.CONTACT_FROM_EMAIL || "Bankers Vascular Centre <onboarding@resend.dev>",
      to: [QUIZ_RECIPIENT],
      subject: "BnG Con 2026 – Quiz Response",
      html: email.html,
      text: email.text,
    }),
  });
  if (!response.ok) throw new Error(`Resend rejected quiz response (${response.status})`);
}

export async function submitQuiz(request, env) {
  if (request.method !== "POST") return json({ ok: false, error: "Method not allowed" }, 405);
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  if (rateLimited(ip)) return json({ ok: false, error: "Too many submissions. Please try again shortly." }, 429);

  let body;
  try { body = await request.json(); } catch { return json({ ok: false, error: "Malformed request" }, 400); }
  if (!(await quizIsActive(request, env))) return json({ ok: false, error: "The quiz is not active yet." }, 403);

  const name = clean(body.participantName || body.name, 120);
  const registrationId = clean(body.registrationId || body.mobile, 40);
  const category = clean(body.category, 80);
  const answers = Array.isArray(body.answers) ? body.answers.map((answer) => clean(answer, 1).toUpperCase()) : [];
  const completionTime = Number(body.completionTime);
  const submissionId = clean(body.submissionId || request.headers.get("Idempotency-Key"), 100);

  if (!validParticipantName(name)) return json({ ok: false, error: "Please enter your name." }, 400);
  if (!validRegistrationId(registrationId)) return json({ ok: false, error: "Please enter your registration ID or mobile number." }, 400);
  if (category !== QUIZ_CATEGORY) return json({ ok: false, error: "Invalid quiz category." }, 400);
  if (answers.length !== QUIZ_ANSWERS.length || answers.some((answer, index) => !Object.prototype.hasOwnProperty.call(QUIZ_ANSWERS[index].options, answer))) {
    return json({ ok: false, error: "Please answer every quiz question before submitting." }, 400);
  }
  if (!Number.isFinite(completionTime) || completionTime < 0 || completionTime > 86_400) {
    return json({ ok: false, error: "Invalid quiz completion time." }, 400);
  }
  if (!/^[A-Za-z0-9._-]{12,100}$/.test(submissionId)) {
    return json({ ok: false, error: "Invalid submission identifier." }, 400);
  }

  if (claimedSubmissions.has(submissionId)) {
    return json({ ok: true, duplicate: true });
  }
  claimedSubmissions.set(submissionId, Date.now());
  if (claimedSubmissions.size > 5000) claimedSubmissions.clear();

  let review;
  let score;
  try {
    review = buildReview(answers);
    score = review.filter((item) => item.correct).length;
    const submissionData = {
      name,
      registrationId,
      answers,
      score,
      submittedAt: submittedAtIst(),
      submissionId,
    };
    await sendQuizEmail(env, submissionData);
  } catch (error) {
    claimedSubmissions.delete(submissionId);
    console.error("quiz: response email failed", error);
    return json({ ok: false, error: "We could not save your quiz response. Please try again." }, 503);
  }

  return json({
    ok: true,
    duplicate: false,
    correctAnswers: score,
    incorrectAnswers: QUIZ_ANSWERS.length - score,
    totalScore: score,
    percentage: Math.round((score / QUIZ_ANSWERS.length) * 100),
    review,
  });
}
