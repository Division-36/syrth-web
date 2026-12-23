// Cloudflare Pages front door for syrth-web.
//
// Pages can host the public edge and the UI, but it cannot run the Python
// scanner: it has no git, no subprocess, no persistent filesystem. So this
// Worker is the front door and `ORIGIN` is the https origin of the Python
// service (one Linux host, or Cloudflare Containers). When `ORIGIN` is unset the
// front door still answers with the project page and an explicit status.

const LANDING = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SYRTH · trace certificates for Python</title>
<meta name="description" content="SYRTH maps source-to-sink paths in Python as trace certificates. A risk-surface map, not a verdict.">
<style>
:root {
  --bg: #0d0e12; --panel: #14161c; --line: #262a34; --ink: #e8e9ee; --dim: #9298a8;
  --accent: #8b5cf6; --accent-soft: #a78bfa; --source: #38bdf8; --sink: #fb7185; --ok: #34d399;
  --mono: ui-monospace, "SFMono-Regular", "JetBrains Mono", Menlo, Consolas, monospace;
  --sans: ui-sans-serif, system-ui, "Inter", "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.6 var(--sans);
  background-image: radial-gradient(circle at 18% -10%, #1b1530 0, transparent 38%),
    linear-gradient(var(--line) 1px, transparent 1px),
    linear-gradient(90deg, var(--line) 1px, transparent 1px);
  background-size: auto, 48px 48px, 48px 48px;
  background-position: center, center, center; }
a { color: var(--accent-soft); text-decoration: none; }
a:hover { text-decoration: underline; }
.shell { max-width: 1060px; margin: 0 auto; padding: 0 28px; min-height: 100vh;
  display: flex; flex-direction: column; }
header { display: flex; align-items: center; justify-content: space-between;
  padding: 22px 0; border-bottom: 1px solid var(--line); }
.brand { display: flex; align-items: center; gap: 12px; font: 600 15px var(--mono);
  letter-spacing: .18em; }
.brand small { color: var(--dim); font-weight: 400; letter-spacing: .08em; }
nav { display: flex; gap: 22px; font: 12px var(--mono); letter-spacing: .06em; }
nav a { color: var(--dim); }
nav a:hover { color: var(--ink); }
main { flex: 1; padding: 72px 0 48px; }
.kicker { font: 12px var(--mono); letter-spacing: .16em; text-transform: uppercase;
  color: var(--accent-soft); margin: 0 0 18px; }
h1 { font-size: clamp(40px, 7vw, 76px); line-height: 1.02; letter-spacing: -.03em;
  margin: 0 0 22px; font-weight: 650; }
h1 em { font-style: normal; color: var(--dim); }
.lead { max-width: 620px; color: var(--dim); font-size: 17px; margin: 0 0 34px; }
.lead strong { color: var(--ink); font-weight: 500; }
.path { border: 1px solid var(--line); background: rgba(20, 22, 28, .85); border-radius: 10px;
  max-width: 560px; overflow: hidden; }
.node { display: grid; grid-template-columns: 4.2rem 6.4rem minmax(0, 1fr); gap: 12px;
  align-items: baseline; padding: 9px 16px; border-bottom: 1px solid var(--line);
  font: 12px var(--mono); }
.node:last-child { border-bottom: 0; }
.node .l { color: var(--dim); }
.node .k { text-transform: uppercase; letter-spacing: .1em; font-size: 10px; }
.node .d { color: var(--ink); overflow-wrap: anywhere; }
.source .k { color: var(--source); } .prop .k { color: var(--accent-soft); }
.sink .k { color: var(--sink); }
.status { display: inline-flex; align-items: center; gap: 9px; margin-top: 26px;
  font: 12px var(--mono); color: var(--dim); border: 1px solid var(--line);
  border-radius: 999px; padding: 7px 14px; background: var(--panel); }
.dot { width: 7px; height: 7px; border-radius: 50%; background: var(--ok);
  box-shadow: 0 0 0 4px rgba(52, 211, 153, .12); }
.steps { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1px;
  margin-top: 56px; background: var(--line); border: 1px solid var(--line);
  border-radius: 10px; overflow: hidden; }
.step { background: var(--panel); padding: 18px; }
.step b { display: block; font: 12px var(--mono); color: var(--accent-soft);
  letter-spacing: .08em; margin-bottom: 6px; }
.step span { font-weight: 600; } .step p { margin: 6px 0 0; color: var(--dim); font-size: 13px; }
footer { border-top: 1px solid var(--line); padding: 20px 0 30px; display: flex;
  justify-content: space-between; gap: 18px; flex-wrap: wrap;
  font: 11px var(--mono); color: var(--dim); letter-spacing: .04em; }
footer .sponsors a { color: var(--dim); }
@media (max-width: 720px) {
  .steps { grid-template-columns: 1fr 1fr; }
  main { padding-top: 44px; }
  nav { gap: 14px; }
}
</style>
</head>
<body>
<div class="shell">
  <header>
    <div class="brand">
      <svg width="22" height="22" viewBox="0 0 22 22" fill="none" aria-hidden="true">
        <path d="M3 5h5l3 3h5l3 3" stroke="#8b5cf6" stroke-width="1.6" stroke-linecap="round"/>
        <circle cx="3" cy="5" r="2" fill="#38bdf8"/>
        <circle cx="19" cy="14" r="2" fill="#fb7185"/>
        <circle cx="11" cy="8" r="1.6" fill="#a78bfa"/>
        <circle cx="14" cy="11" r="1.6" fill="#a78bfa"/>
      </svg>
      SYRTH <small>hosted</small>
    </div>
    <nav>
      <a href="https://github.com/Division-36/Syrth">source</a>
      <a href="https://github.com/Division-36/syrth-web">service</a>
      <a href="https://github.com/Division-36/syrth-web/blob/main/openapi.yaml">api</a>
    </nav>
  </header>
  <main>
    <p class="kicker">python · static analysis · trace certificates</p>
    <h1>Read the path.<br><em>Not a score.</em></h1>
    <p class="lead">Every finding is a <strong>source-to-sink path</strong> with a
      structural identity: its origins, the guards it passed, every step. Evidence
      of reachability, not proof of exploitability. A risk-surface map, not a
      verdict.</p>
    <div class="path" aria-label="example trace certificate">
      <div class="node source"><span class="l">L25</span><span class="k">source</span><span class="d">request.POST.get</span></div>
      <div class="node prop"><span class="l">L26</span><span class="k">propagate</span><span class="d">arg cmd</span></div>
      <div class="node sink"><span class="l">L26</span><span class="k">sink</span><span class="d">os.popen(cmd)</span></div>
    </div>
    <div class="status"><span class="dot"></span> front door live · scanner origin __ORIGIN_STATE__</div>
    <div class="steps">
      <div class="step"><b>01</b><span>paste</span><p>A GitHub or GitLab URL, an optional ref and token.</p></div>
      <div class="step"><b>02</b><span>scan</span><p>SYRTH parses the checkout offline. It never runs or installs it.</p></div>
      <div class="step"><b>03</b><span>read</span><p>The certificate: path, origins, guards, every step.</p></div>
      <div class="step"><b>04</b><span>keep</span><p>Permissive licences feed the open dataset; everything else expires.</p></div>
    </div>
  </main>
  <footer>
    <span>evidence of reachability, not proof of exploitability</span>
    <span class="sponsors">supported by <a href="https://sentry.io">Sentry</a> · <a href="https://bump.sh">Bump.sh</a> · <a href="https://www.appsignal.com">AppSignal</a> · <a href="https://www.bugsnag.com">Bugsnag</a></span>
  </footer>
</div>
</body>
</html>`;

function landing(originConfigured) {
  return LANDING.replace(
    "__ORIGIN_STATE__",
    originConfigured ? "connected" : "pending",
  );
}

function json(value, status = 200) {
  return new Response(JSON.stringify(value, null, 2) + "\n", {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const originRaw = (env.ORIGIN || "").trim();

    if (!originRaw) {
      if (url.pathname === "/" || url.pathname === "/index.html") {
        return new Response(landing(false), {
          headers: {
            "content-type": "text/html; charset=utf-8",
            "cache-control": "public, max-age=60",
            "x-syrth-front-door": "pages",
          },
        });
      }
      if (url.pathname === "/frontdoor.json") {
        return json({ service: "syrth-web", front_door: "pages", origin_configured: false });
      }
      return new Response(
        "The scanner origin is not configured yet. The front door is live; " +
          "set the ORIGIN variable of this Pages project to the https origin of syrth-web.\n",
        { status: 503, headers: { "content-type": "text/plain; charset=utf-8" } },
      );
    }

    let origin;
    try {
      origin = new URL(originRaw);
    } catch {
      return new Response("ORIGIN is not a valid URL.\n", { status: 500 });
    }
    if (origin.protocol !== "https:") {
      return new Response("ORIGIN must be https.\n", { status: 500 });
    }

    const target = new URL(url.pathname + url.search, origin);
    const headers = new Headers(request.headers);
    headers.set("X-Forwarded-Host", url.host);
    headers.set("X-Forwarded-Proto", "https");
    const clientIp = request.headers.get("CF-Connecting-IP");
    if (clientIp) headers.set("X-Real-IP", clientIp);

    const init = { method: request.method, headers, redirect: "manual" };
    if (request.method !== "GET" && request.method !== "HEAD" && request.body) {
      init.body = request.body;
    }

    let response;
    try {
      response = await fetch(target, init);
    } catch {
      return new Response("The scanner origin is unreachable.\n", {
        status: 502,
        headers: { "content-type": "text/plain; charset=utf-8" },
      });
    }
    const out = new Headers(response.headers);
    out.delete("cf-cache-status");
    out.set("x-syrth-front-door", "pages");
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers: out,
    });
  },
};
