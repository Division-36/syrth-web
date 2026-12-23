# syrth-web on Cloudflare Pages

The public site is a Cloudflare Pages project with a Worker front door
(`cloudflare/pages/_worker.js`). The project is `syrth` and its subdomain is
`https://syrth-a38.pages.dev` (`syrth.pages.dev` was already taken).

## What Pages can and cannot host

Pages runs static assets and JavaScript Workers. It cannot run the scanner: the
scanner needs `git`, a subprocess, a writable checkout and a persistent store.
Putting the scanner on Pages would mean rewriting SYRTH for a different runtime,
which this project does not do.

So the deployment is split, and the split is the point:

```
browser -> syrth-a38.pages.dev (Pages Worker: front door)
        -> https origin of the Python service (Linux host or Containers)
        -> Neon Postgres (the deployed store) + object storage for artifacts
```

The front door proxies everything to `ORIGIN` and adds no analysis of its own.
Without `ORIGIN` it serves the project page and answers `503` for the app
routes, which makes a half-configured deployment obvious instead of broken.

## Deploy the front door

```console
cd syrth-web
npx wrangler pages deploy cloudflare/pages --project-name syrth --branch main
```

Set the origin of the Python service (Pages project -> Settings -> Variables,
or `npx wrangler pages secret put ORIGIN --project-name syrth`) and redeploy.
`ORIGIN` must be `https`; the Worker refuses anything else.

## What is true today

- The Pages project exists and the front door is tested locally with Node
  (`landing 200`, `no origin 503`, `insecure origin 500`, `dead origin 502`).
- The Python origin is not deployed yet. It is the Docker image in this
  repository, and it needs a host with a persistent volume or Neon plus object
  storage.
- The Pages project has no custom domain: the account has no zones yet.
