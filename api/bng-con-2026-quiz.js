const QUIZ_CATEGORY = "Varicose Veins";
const QUESTION_KEYS = ["A", "B", "C", "D"];
const QUIZ_ANSWERS = [
  {
    correct: "D",
    allowed: ["A", "B", "C", "D"],
    explanation: "Stripping and ligation is a traditional surgical method that removes or ties off affected veins.",
  },
  {
    correct: "C",
    allowed: ["A", "B", "C", "D"],
    explanation: "VenaSeal uses a medical adhesive to close the vein rather than heat-based energy.",
  },
  {
    correct: "B",
    allowed: ["A", "B"],
    explanation: "No. Varicose veins can be associated with symptoms and underlying venous disease, so medical evaluation may be appropriate.",
  },
  {
    correct: "A",
    allowed: ["A", "B"],
    explanation: "Yes. Persistent leg pain should be assessed by a qualified clinician even when enlarged veins are not visible.",
  },
  {
    correct: "D",
    allowed: ["A", "B", "C", "D"],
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

function base64Url(value) {
  const bytes = value instanceof ArrayBuffer ? new Uint8Array(value) : new TextEncoder().encode(value);
  let binary = "";
  bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function pemToArrayBuffer(pem) {
  const base64 = String(pem || "").replace(/\\n/g, "\n")
    .replace("-----BEGIN PRIVATE KEY-----", "")
    .replace("-----END PRIVATE KEY-----", "")
    .replace(/\s/g, "");
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes.buffer;
}

async function googleAccessToken(env) {
  if (!env.GOOGLE_SHEETS_SERVICE_ACCOUNT_EMAIL || !env.GOOGLE_SHEETS_PRIVATE_KEY) {
    throw new Error("Google Sheets service account is not configured");
  }
  const now = Math.floor(Date.now() / 1000);
  const header = base64Url(JSON.stringify({ alg: "RS256", typ: "JWT" }));
  const claims = base64Url(JSON.stringify({
    iss: env.GOOGLE_SHEETS_SERVICE_ACCOUNT_EMAIL,
    scope: "https://www.googleapis.com/auth/spreadsheets",
    aud: "https://oauth2.googleapis.com/token",
    iat: now,
    exp: now + 3600,
  }));
  const unsigned = `${header}.${claims}`;
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemToArrayBuffer(env.GOOGLE_SHEETS_PRIVATE_KEY),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5",
    key,
    new TextEncoder().encode(unsigned),
  );
  const assertion = `${unsigned}.${base64Url(signature)}`;
  const response = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
      assertion,
    }),
  });
  if (!response.ok) throw new Error("Google token request failed");
  const body = await response.json();
  if (!body.access_token) throw new Error("Google token response was incomplete");
  return body.access_token;
}

async function sheetRequest(env, path, init = {}) {
  if (!env.QUIZ_SHEET_ID) throw new Error("Quiz response Sheet is not configured");
  const token = await googleAccessToken(env);
  const response = await fetch(`https://sheets.googleapis.com/v4/spreadsheets/${encodeURIComponent(env.QUIZ_SHEET_ID)}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });
  if (!response.ok) throw new Error("Google Sheets request failed");
  return response.json();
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

async function existingSubmission(env, submissionId) {
  const range = encodeURIComponent("Sheet1!O:O");
  const result = await sheetRequest(env, `/values/${range}`);
  return (result.values || []).some((row) => row && row[0] === submissionId);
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

  if (name.length < 2) return json({ ok: false, error: "Please enter your name." }, 400);
  if (category !== QUIZ_CATEGORY) return json({ ok: false, error: "Invalid quiz category." }, 400);
  if (answers.length !== QUIZ_ANSWERS.length || answers.some((answer, index) => !QUIZ_ANSWERS[index].allowed.includes(answer))) {
    return json({ ok: false, error: "Please answer every quiz question before submitting." }, 400);
  }
  if (!Number.isFinite(completionTime) || completionTime < 0 || completionTime > 86_400) {
    return json({ ok: false, error: "Invalid quiz completion time." }, 400);
  }
  if (!/^[A-Za-z0-9._-]{12,100}$/.test(submissionId)) {
    return json({ ok: false, error: "Invalid submission identifier." }, 400);
  }

  if (claimedSubmissions.has(submissionId) || await existingSubmission(env, submissionId)) {
    return json({ ok: true, duplicate: true });
  }

  const review = buildReview(answers);
  const score = review.filter((item) => item.correct).length;
  const row = [[
    name,
    registrationId,
    QUIZ_CATEGORY,
    new Date().toISOString(),
    answers[0],
    answers[1],
    answers[2],
    answers[3],
    answers[4],
    score,
    QUIZ_ANSWERS.length - score,
    score,
    `${Math.round((score / QUIZ_ANSWERS.length) * 100)}%`,
    `${Math.round(completionTime)} seconds`,
    submissionId,
  ]];

  try {
    const range = encodeURIComponent("Sheet1!A:O");
    await sheetRequest(env, `/values/${range}:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`, {
      method: "POST",
      body: JSON.stringify({ values: row }),
    });
    claimedSubmissions.set(submissionId, Date.now());
    if (claimedSubmissions.size > 5000) claimedSubmissions.clear();
  } catch (error) {
    console.error("quiz: response storage failed", error);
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
